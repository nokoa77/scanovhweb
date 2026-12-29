import json
import logging
import time
from threading import Lock, Thread

from .llm import LLMClient
from .models import ScanReport
from .notifier import EmailNotifier
from .ovh import OVHClient
from .storage import StateStore
from .timezone import now

logger = logging.getLogger(__name__)


class ScanManager:
    SCAN_STEP_TOTAL = 5
    BUDGET_THRESHOLD = 0.75

    def __init__(
        self,
        store: StateStore,
        client: OVHClient,
        notifier: EmailNotifier,
        llm: LLMClient | None = None,
    ):
        self.store = store
        self.client = client
        self.notifier = notifier
        self.llm = llm
        self._lock = Lock()
        self._thread: Thread | None = None

    def _set_progress(self, step: int, message: str) -> None:
        self.store.set_scan_progress(
            f"Étape {step} sur {self.SCAN_STEP_TOTAL} — {message}"
        )

    @property
    def scanning(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive())

    def start_scan(self, auto: bool = False) -> bool:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self._set_progress(1, "Récupération et vérification des offres OVH…")
            logger.info("Scan started (auto=%s)", auto)
            self._thread = Thread(target=self._run, args=(auto,), daemon=True)
            self._thread.start()
            return True

    def _run(self, auto: bool = False) -> None:
        if self.llm and hasattr(self.llm, "reset_usage"):
            self.llm.reset_usage()
        try:
            self._set_progress(1, "Récupération et vérification des offres OVH…")
            variants, warnings = self.client.scan(
                self.store.active_filter(),
                progress=lambda message: self._set_progress(1, message),
            )

            previous_report = self.store.report()
            previous_keys = self.store.previous_keys()
            if self.llm and self.llm.enabled:
                self._set_progress(2, "Analyse LLM des variantes…")
                warnings.extend(
                    self._enrich_variants(variants, previous_report, auto=auto)
                )
            else:
                self._set_progress(2, "Analyse LLM désactivée")

            self._set_progress(3, "Comparaison avec le scan précédent…")
            current_keys = {variant.key for variant in variants}
            identical = self._is_identical(previous_report, variants)

            new_keys = current_keys - previous_keys
            if self.notifier.enabled and new_keys:
                self._set_progress(4, "Envoi des notifications email…")
                new_variants = [
                    variant for variant in variants if variant.key in new_keys
                ]
                try:
                    self.notifier.send_new(new_variants)
                except Exception as exc:
                    logger.warning("Email failed: %s", exc)
                    warnings.append(f"Email : {exc}")
            elif self.notifier.enabled:
                self._set_progress(4, "Aucune nouvelle offre à notifier")
            else:
                self._set_progress(4, "Notifications email désactivées")

            self._set_progress(5, "Sauvegarde du scan…")
            report = ScanReport(
                scanned_at=now().isoformat(),
                variants=variants,
                warnings=warnings,
                new_keys=sorted(new_keys),
                auto=auto,
                identical=identical,
            )
            self.store.save_scan(report.to_dict(), current_keys)
            logger.info("Scan completed: %d variants", len(variants))
        except Exception as exc:
            logger.error("Scan failed: %s", exc)
            self.store.set_error(str(exc))
        finally:
            if self.llm and hasattr(self.llm, "usage_summary"):
                usage = self.llm.usage_summary()
                logger.info(
                    "LLM scan usage auto=%s calls=%d prompt_tokens=%d completion_tokens=%d total_tokens=%d cached_tokens=%d",
                    auto,
                    usage["calls"],
                    usage["prompt_tokens"],
                    usage["completion_tokens"],
                    usage["total_tokens"],
                    usage["cached_tokens"],
                )

    @staticmethod
    def _value(variant, key):
        if isinstance(variant, dict):
            return variant.get(key)
        return getattr(variant, key, None)

    @classmethod
    def _over_budget(cls, reference, variant) -> bool:
        price = cls._value(variant, "price_ttc")
        return (
            price is not None
            and reference.price_ttc > 0
            and price
            > reference.price_ttc * (1 + reference.budget_max_percent / 100)
        )

    @classmethod
    def _budget_template(cls, reference, variant) -> str:
        price = cls._value(variant, "price_ttc")
        percent = (price / reference.price_ttc - 1) * 100
        price_text = f"{price:.2f} € TTC/mois".replace(".", ",")
        budget_text = f"{reference.budget_max_percent:g}".replace(".", ",")
        return (
            f"Cette variante à {price_text} ({percent:+.0f} %) "
            f"dépasse ton plafond de +{budget_text} % et n'est pas intéressante."
        )

    @classmethod
    def _analysis_signature(cls, reference, variant, model: str = "") -> str:
        keys = (
            "server",
            "cpu_model",
            "cores",
            "threads",
            "cpu_frequency",
            "ram",
            "disks",
            "price_ht",
            "price_ttc",
            "installation_ht",
            "installation_ttc",
        )
        payload = {
            "model": model,
            "reference": reference.to_dict(),
            "variant": {key: cls._value(variant, key) for key in keys},
            "preferences": "ram_disk_cpu_price",
        }
        return json.dumps(payload, sort_keys=True, ensure_ascii=False)

    def _plan_enrichment(self, variants, previous_report):
        reference = self.store.reference()
        cache = self.store.llm_analysis_cache()
        model = getattr(self.llm, "model", "") if self.llm else ""
        previous_by_key = {}
        for previous in (previous_report or {}).get("variants", []):
            key = self._value(previous, "key")
            if key:
                previous_by_key[key] = previous

        pending = []
        template_count = 0
        reused_count = 0
        cached_count = 0
        for variant in variants:
            if self._over_budget(reference, variant):
                variant.llm_analysis = self._budget_template(reference, variant)
                template_count += 1
                continue

            previous = previous_by_key.get(self._value(variant, "key"))
            previous_analysis = (
                self._value(previous, "llm_analysis") if previous else None
            )
            if previous_analysis and self._analysis_signature(
                reference, previous, model
            ) == self._analysis_signature(reference, variant, model):
                variant.llm_analysis = previous_analysis
                reused_count += 1
                continue

            if self._value(variant, "price_ttc") is None or reference.price_ttc <= 0:
                budget_text = f"{reference.budget_max_percent:g}".replace(".", ",")
                variant.llm_analysis = (
                    "Prix de référence ou de variante inconnu : impossible "
                    f"d'évaluer le budget de +{budget_text} %."
                )
                template_count += 1
                continue

            signature = self._analysis_signature(reference, variant, model)
            if signature in cache:
                variant.llm_analysis = cache[signature]
                cached_count += 1
                continue
            pending.append((variant, signature))

        logger.info(
            "LLM enrichment planned variants=%d pending=%d template=%d reused=%d cached=%d",
            len(variants),
            len(pending),
            template_count,
            reused_count,
            cached_count,
        )
        return reference, cache, pending

    def _wait_for_batch(self, job_id: str) -> dict:
        while True:
            job = self.llm.get_batch_job(job_id)
            status = str(job.get("status", "QUEUED")).upper()
            self._set_progress(2, f"Analyse Batch {job_id} : {status}")
            if status in {"QUEUED", "RUNNING"}:
                time.sleep(getattr(self.llm, "batch_poll_interval", 0))
                continue
            if status != "SUCCESS":
                raise RuntimeError(f"Batch LLM {job_id}: {status}")
            return job

    def _enrich_variants(
        self, variants, previous_report=None, auto: bool = False
    ) -> list[str]:
        reference, cache, pending = self._plan_enrichment(variants, previous_report)
        warnings: list[str] = []
        if auto and pending and getattr(self.llm, "supports_batch", True):
            try:
                job = self.llm.create_variant_batch(
                    reference, [variant for variant, _ in pending]
                )
                job_id = job.get("id") if isinstance(job, dict) else str(job)
                if not job_id:
                    raise RuntimeError("Batch LLM sans identifiant")
                job = self._wait_for_batch(job_id)
                result = self.llm.download_batch_results(job)
                if isinstance(result, tuple):
                    analyses, batch_warnings = result
                    warnings.extend(batch_warnings)
                else:
                    analyses = result
                for variant, signature in pending:
                    analysis = analyses.get(self._value(variant, "key"))
                    if analysis is None:
                        warnings.append(
                            f"Analyse Batch absente pour {self._value(variant, 'server')}"
                        )
                        continue
                    variant.llm_analysis = analysis
                    cache[signature] = analysis
            except Exception as exc:
                logger.warning("Batch LLM failed: %s", exc)
                warnings.append(f"Batch LLM : {exc}")
        else:
            for index, (variant, signature) in enumerate(pending, start=1):
                self._set_progress(
                    2, f"Analyse LLM de l'offre {index} sur {len(pending)}…"
                )
                try:
                    analysis = self.llm.analyze_variant(reference, variant)
                except Exception as exc:
                    logger.warning("LLM analysis failed: %s", exc)
                    warnings.append(f"Analyse LLM : {exc}")
                    continue
                variant.llm_analysis = analysis
                cache[signature] = analysis
        self.store.save_llm_analysis_cache(cache)
        return warnings

    @staticmethod
    def _fingerprint(variants) -> list[tuple]:
        fingerprint = []
        for variant in variants:
            if isinstance(variant, dict):
                def value(key):
                    return variant.get(key)
            else:
                def value(key):
                    return getattr(variant, key, None)
            fingerprint.append(
                (
                    value("key"),
                    value("availability"),
                    value("price_ht"),
                    value("price_ttc"),
                    value("installation_ht"),
                    value("installation_ttc"),
                    value("location"),
                    value("ram"),
                    value("disks"),
                )
            )
        return sorted(fingerprint)

    @classmethod
    def _is_identical(cls, previous_report: dict | None, variants) -> bool:
        if not previous_report:
            return False
        return cls._fingerprint(previous_report.get("variants", [])) == cls._fingerprint(
            variants
        )
