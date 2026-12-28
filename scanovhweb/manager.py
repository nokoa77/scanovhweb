import json
import logging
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
        try:
            self._set_progress(1, "Récupération et vérification des offres OVH…")
            variants, warnings = self.client.scan(
                self.store.active_filter(),
                progress=lambda message: self._set_progress(1, message),
            )

            if self.llm and self.llm.enabled:
                self._set_progress(2, "Analyse LLM des variantes…")
                warnings.extend(self._enrich_variants(variants))
            else:
                self._set_progress(2, "Analyse LLM désactivée")

            self._set_progress(3, "Comparaison avec le scan précédent…")
            previous_report = self.store.report()
            previous_keys = self.store.previous_keys()
            current_keys = {variant.key for variant in variants}
            new_keys = current_keys - previous_keys
            identical = self._is_identical(previous_report, variants)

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

    @staticmethod
    def _analysis_signature(reference, variant) -> str:
        payload = {
            "reference": reference.to_dict(),
            "variant": {
                "server": variant.server,
                "cpu_model": variant.cpu_model,
                "cores": variant.cores,
                "threads": variant.threads,
                "cpu_frequency": variant.cpu_frequency,
                "ram": variant.ram,
                "disks": variant.disks,
                "price_ht": variant.price_ht,
                "price_ttc": variant.price_ttc,
                "installation_ht": variant.installation_ht,
                "installation_ttc": variant.installation_ttc,
            },
            "preferences": "ram_disk_cpu_price",
        }
        return json.dumps(payload, sort_keys=True, ensure_ascii=False)

    def _enrich_variants(self, variants) -> list[str]:
        cache = self.store.llm_analysis_cache()
        reference = self.store.reference()
        warnings: list[str] = []
        total = len(variants)
        for index, variant in enumerate(variants, start=1):
            self._set_progress(2, f"Analyse LLM de l'offre {index} sur {total}…")
            signature = self._analysis_signature(reference, variant)
            if signature in cache:
                variant.llm_analysis = cache[signature]
                continue
            try:
                analysis = self.llm.analyze_variant(reference, variant)
                variant.llm_analysis = analysis
                cache[signature] = analysis
            except Exception as exc:
                logger.warning("LLM analysis failed: %s", exc)
                warnings.append(f"Analyse LLM : {exc}")
        self.store.save_llm_analysis_cache(cache)
        return warnings
