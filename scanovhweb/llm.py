import json
import logging
import os
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .criteria import optional_float as parse_optional_float
from .criteria import parse_description_criteria
from .disks import (
    disk_types_from_description,
    ensure_name_has_disk_criteria,
    normalize_disk_types,
)
from .models import Filters, OfferVariant, ReferenceConfig

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "mistral-5-flash"
DEFAULT_REASONING_EFFORT = "high"
ANALYSIS_MAX_TOKENS = 300
FILTER_MAX_TOKENS = 500
PROMPT_CACHE_KEY = "scanovhweb-reference"


class LLMAPIError(RuntimeError):
    def __init__(self, status: int | None, message: str):
        super().__init__(message)
        self.status = status


class LLMClient:
    def __init__(self, env=None):
        env = env if env is not None else os.environ
        provider = str(env.get("LLM_PROVIDER", "mistral") or "mistral").strip().lower()
        provider_aliases = {
            "mistral": "mistral",
            "mistral-ai": "mistral",
            "openai": "openai-compatible",
            "openai-compatible": "openai-compatible",
            "local": "openai-compatible",
            "local-openai": "openai-compatible",
        }
        if provider not in provider_aliases:
            raise ValueError(f"LLM_PROVIDER non pris en charge : {provider}")
        self.provider = provider_aliases[provider]
        self.is_mistral = self.provider == "mistral"
        self.api_key = env.get("LLM_API_KEY", "")
        default_base_url = "https://api.mistral.ai/v1" if self.is_mistral else ""
        self.base_url = (env.get("LLM_BASE_URL") or default_base_url).rstrip("/")
        self.model = env.get("LLM_MODEL") or env.get("MISTRAL_MODEL") or DEFAULT_MODEL
        self.default_reasoning_effort = env.get(
            "LLM_REASONING_EFFORT", DEFAULT_REASONING_EFFORT
        )
        self.timeout = int(env.get("LLM_TIMEOUT", "60") or 60)
        self.batch_poll_interval = float(env.get("LLM_BATCH_POLL_INTERVAL", "30"))
        self.reset_usage()

    @property
    def enabled(self) -> bool:
        return bool(
            self.base_url and self.model and (self.api_key or not self.is_mistral)
        )

    @property
    def supports_batch(self) -> bool:
        return self.is_mistral

    def _configuration_error(self) -> RuntimeError:
        if self.is_mistral and not self.api_key:
            return RuntimeError("LLM_API_KEY manquant dans .env")
        return RuntimeError(
            "LLM non configuré : renseignez LLM_PROVIDER, LLM_BASE_URL et LLM_MODEL"
        )

    def reset_usage(self) -> None:
        self._usage = {
            "calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cached_tokens": 0,
        }

    def usage_summary(self) -> dict[str, int]:
        return dict(self._usage)

    def _record_usage(self, usage: dict | None) -> None:
        usage = usage or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
        completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        total_value = usage.get("total_tokens")
        total_tokens = (
            int(total_value)
            if total_value is not None
            else prompt_tokens + completion_tokens
        )
        details = usage.get("prompt_tokens_details") or {}
        cached_tokens = int(
            details.get("cached_tokens", usage.get("cached_tokens", 0)) or 0
        )
        self._usage["prompt_tokens"] += prompt_tokens
        self._usage["completion_tokens"] += completion_tokens
        self._usage["total_tokens"] += total_tokens
        self._usage["cached_tokens"] += cached_tokens

    @staticmethod
    def _error_message(body: bytes) -> str:
        text = body.decode("utf-8", errors="replace").strip()
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                message = data.get("message") or data.get("error") or data
                if isinstance(message, dict):
                    message = message.get("message") or str(message)
                return str(message)[:500]
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
        return text[:500] or "Erreur API inconnue"

    def _request_bytes(
        self,
        method: str,
        path: str,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        if not self.enabled:
            raise self._configuration_error()
        request_headers = {}
        if self.api_key:
            request_headers["Authorization"] = f"Bearer {self.api_key}"
        if headers:
            request_headers.update(headers)
        if data is not None and "Content-Type" not in request_headers:
            request_headers["Content-Type"] = "application/json"
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            headers=request_headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return response.read()
        except HTTPError as exc:
            message = self._error_message(exc.read())
            logger.warning(
                "LLM HTTP error method=%s path=%s status=%s message=%s",
                method,
                path,
                exc.code,
                message,
            )
            raise LLMAPIError(exc.code, message) from exc
        except URLError as exc:
            logger.warning(
                "LLM connection error method=%s path=%s reason=%s",
                method,
                path,
                exc.reason,
            )
            raise LLMAPIError(None, f"LLM request failed: {exc.reason}") from exc

    def _request_json(
        self, method: str, path: str, payload: dict | None = None
    ):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        raw = self._request_bytes(method, path, data)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("LLM réponse JSON invalide") from exc

    @staticmethod
    def _is_reasoning_error(error: LLMAPIError) -> bool:
        message = str(error).lower()
        return "reasoning" in message or "effort" in message

    def _chat_request(self, payload: dict, allow_fallback: bool = True) -> dict:
        try:
            return self._request_json("POST", "/chat/completions", payload)
        except LLMAPIError as exc:
            if allow_fallback and exc.status == 400:
                retry_payload = dict(payload)
                message = str(exc).lower()
                if "temperature" in retry_payload and "temperature" in message:
                    logger.warning(
                        "temperature refusée par le modèle %s ; nouvelle tentative sans ce paramètre",
                        self.model,
                    )
                    retry_payload.pop("temperature", None)
                    return self._chat_request(retry_payload, allow_fallback=True)
                if "reasoning_effort" in retry_payload and self._is_reasoning_error(exc):
                    logger.warning(
                        "reasoning_effort refusé par le modèle %s ; nouvelle tentative sans ce paramètre",
                        self.model,
                    )
                    retry_payload.pop("reasoning_effort", None)
                    retry_payload.pop("temperature", None)
                    return self._chat_request(retry_payload, allow_fallback=False)
            raise

    def _build_chat_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        reasoning_effort: str | None,
        prompt_cache_key: str | None,
        temperature: float = 0.2,
    ) -> dict:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
        }
        if self.is_mistral:
            if reasoning_effort is not None:
                payload["reasoning_effort"] = reasoning_effort
            else:
                payload["temperature"] = temperature
            if prompt_cache_key:
                payload["prompt_cache_key"] = prompt_cache_key
        else:
            payload["temperature"] = temperature
        return payload

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = ANALYSIS_MAX_TOKENS,
        reasoning_effort: str | None = None,
        prompt_cache_key: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        if not self.enabled:
            raise self._configuration_error()
        self._usage["calls"] += 1
        if self.is_mistral and reasoning_effort is None:
            reasoning_effort = self.default_reasoning_effort
        elif not self.is_mistral:
            reasoning_effort = None
            prompt_cache_key = None
        payload = self._build_chat_payload(
            system_prompt,
            user_prompt,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
            prompt_cache_key=prompt_cache_key,
            temperature=temperature,
        )
        logger.debug(
            "LLM chat request provider=%s model=%s max_tokens=%d reasoning=%s",
            self.provider,
            self.model,
            max_tokens,
            reasoning_effort,
        )
        try:
            data = self._chat_request(payload)
        except Exception:
            logger.exception(
                "LLM chat failed provider=%s model=%s", self.provider, self.model
            )
            raise
        self._record_usage(data.get("usage"))
        return self._content_text(data["choices"][0]["message"]["content"])

    @staticmethod
    def _content_text(content) -> str:
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict):
                    text = part.get("text") or part.get("content")
                    if isinstance(text, str):
                        parts.append(text)
            return "".join(parts).strip()
        if isinstance(content, dict):
            text = content.get("text") or content.get("content")
            return str(text or "").strip()
        return str(content or "").strip()

    @staticmethod
    def _extract_json(content) -> dict:
        if isinstance(content, dict):
            return content
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Réponse LLM invalide : contenu vide")
        decoder = json.JSONDecoder()
        for index, character in enumerate(content):
            if character != "{":
                continue
            try:
                value, _ = decoder.raw_decode(content[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
        raise ValueError("Réponse LLM invalide : objet JSON introuvable")

    def _fallback_filter(self, description: str) -> Filters | None:
        description = description.strip()
        criteria = parse_description_criteria(description)
        if not criteria:
            return None
        disk_types = criteria.get("disk_types", [])
        exclude_disk_types = criteria.get("exclude_disk_types", [])
        return Filters(
            id=uuid.uuid4().hex,
            name=ensure_name_has_disk_criteria(
                description, disk_types, exclude_disk_types
            ),
            countries=criteria.get("countries", ["FR"]),
            cores=criteria.get("cores"),
            threads=criteria.get("threads"),
            min_ram_gb=criteria.get("min_ram_gb"),
            max_ram_gb=criteria.get("max_ram_gb"),
            min_cpu_frequency_ghz=criteria.get("min_cpu_frequency_ghz"),
            max_cpu_frequency_ghz=criteria.get("max_cpu_frequency_ghz"),
            max_installation_ttc=criteria.get("max_installation_ttc"),
            max_recurring_price_ttc=criteria.get("max_recurring_price_ttc"),
            custom=True,
            disk_types=disk_types,
            exclude_disk_types=exclude_disk_types,
        )

    def generate_filter(self, description: str) -> Filters:
        system_prompt = (
            "Tu génères un filtre éliminatoire de serveurs OVHcloud au format JSON : "
            "les offres non conformes seront retirées du scan. Ne déduis que les critères "
            "explicitement demandés. Champs : name (string), countries (liste de codes pays "
            "ISO 3166-1 alpha-2), cores (entier ou null), threads (entier ou null), "
            "min_cpu_frequency_ghz (nombre ou null), max_cpu_frequency_ghz (nombre ou null), "
            "min_ram_gb (nombre ou null), max_ram_gb (nombre ou null), "
            "max_installation_ttc (nombre ou null), max_recurring_price_ttc (nombre ou null), "
            "disk_types (liste parmi SSD, NVME, SATA ou null), "
            "exclude_disk_types (liste parmi SSD, NVME, SATA ou null). "
            "Le nom doit mentionner tous les critères demandés, notamment les types de disques. "
            "Réponds uniquement avec le JSON."
        )
        logger.info(
            "LLM filter generation requested provider=%s model=%s",
            self.provider,
            self.model,
        )
        content = self.chat(
            system_prompt,
            description,
            max_tokens=FILTER_MAX_TOKENS,
            reasoning_effort="low",
        )
        try:
            data = self._extract_json(content)
        except (TypeError, ValueError) as exc:
            excerpt = content[:300] if isinstance(content, str) else repr(content)[:300]
            logger.warning(
                "Invalid LLM filter response provider=%s model=%s response=%r",
                self.provider,
                self.model,
                excerpt,
            )
            fallback = self._fallback_filter(description)
            if fallback is not None:
                logger.info(
                    "Using deterministic fallback for custom filter countries=%s disk_types=%s",
                    fallback.countries,
                    fallback.disk_types,
                )
                return fallback
            raise ValueError(f"Réponse LLM invalide : {excerpt[:200]}") from exc
        countries = data.get("countries") or ["FR"]
        if isinstance(countries, str):
            countries = [countries]
        if not isinstance(countries, list) or not all(
            isinstance(country, str) for country in countries
        ):
            raise ValueError("countries doit être une liste de codes pays")

        def optional_int(key: str) -> int | None:
            value = data.get(key)
            return int(value) if value is not None else None

        def optional_float(key: str) -> float | None:
            return parse_optional_float(data.get(key))

        description_disk_types, description_exclude = disk_types_from_description(
            description
        )
        if description_disk_types or description_exclude:
            disk_types = description_disk_types
            exclude_disk_types = description_exclude
        else:
            disk_types = normalize_disk_types(data.get("disk_types"))
            exclude_disk_types = normalize_disk_types(data.get("exclude_disk_types"))

        name = ensure_name_has_disk_criteria(
            str(data.get("name") or description), disk_types, exclude_disk_types
        )
        filter = Filters(
            id=uuid.uuid4().hex,
            name=name,
            countries=countries,
            cores=optional_int("cores"),
            threads=optional_int("threads"),
            max_price_ttc=optional_float("max_price_ttc"),
            min_ram_gb=optional_float("min_ram_gb"),
            max_ram_gb=optional_float("max_ram_gb"),
            min_cpu_frequency_ghz=optional_float("min_cpu_frequency_ghz"),
            max_cpu_frequency_ghz=optional_float("max_cpu_frequency_ghz"),
            max_installation_ttc=optional_float("max_installation_ttc"),
            max_recurring_price_ttc=optional_float("max_recurring_price_ttc"),
            custom=True,
            disk_types=disk_types,
            exclude_disk_types=exclude_disk_types,
        )
        logger.info(
            "LLM filter generated provider=%s model=%s countries=%s disk_types=%s",
            self.provider,
            self.model,
            filter.countries,
            filter.disk_types,
        )
        return filter

    @staticmethod
    def variant_prompts(
        reference: ReferenceConfig, variant: OfferVariant
    ) -> tuple[str, str]:
        def money(value: float | None, suffix: str = "") -> str:
            return f"{value:.2f} €{suffix}" if value is not None else "non précisé"

        def installation(ht: float | None, ttc: float | None) -> str:
            parts = []
            if ht is not None:
                parts.append(money(ht, " HT"))
            if ttc is not None:
                parts.append(money(ttc, " TTC"))
            return " / ".join(parts) if parts else "non précisé"

        preferences = str(getattr(reference, "server_preferences", "") or "").strip() or (
            "Aucune préférence détaillée : comparer l’offre au serveur de référence."
        )
        user_prompt = f"""Serveur de référence (pour comparaison) :
- {reference.cores} cœurs / {reference.threads} threads
- {reference.ram_gb} Go de RAM
- {reference.disks}
- CPU {reference.cpu_model}, fréquence {reference.cpu_frequency} GHz
- Loyer récurrent : {money(reference.price_ttc, ' TTC/mois')}
- Installation : {installation(getattr(reference, 'installation_ht', None), getattr(reference, 'installation_ttc', None))}

Préférences de location de l'utilisateur (souhait indicatif, non éliminatoire) :
{preferences}

Variante OVHcloud :
- {variant.server}
- {variant.cores} cœurs / {variant.threads} threads
- {variant.ram} de RAM
- {variant.disks}
- CPU {variant.cpu_model}, fréquence {variant.cpu_frequency or 'non précisée'} GHz
- Loyer récurrent : {money(variant.price_ttc, ' TTC/mois')}
- Installation : {installation(getattr(variant, 'installation_ht', None), getattr(variant, 'installation_ttc', None))}

Consigne : évalue si cette variante répond peu, moyennement ou beaucoup à ces préférences.
Compare la vitesse du CPU, les frais d'installation, le loyer récurrent et la RAM lorsque ces éléments sont mentionnés ou disponibles, avec ou sans comparaison au serveur de référence.
Les préférences ne filtrent pas les offres. Signale toute valeur inconnue."""
        return (
            "Tu compares des configurations de serveurs dédiés, en évaluant leur correspondance aux préférences de l'utilisateur en une phrase courte en français. Ne déduis aucun filtre.",
            user_prompt,
        )

    def analyze_variant(self, reference: ReferenceConfig, variant: OfferVariant) -> str:
        system_prompt, user_prompt = self.variant_prompts(reference, variant)
        return self.chat(
            system_prompt,
            user_prompt,
            max_tokens=ANALYSIS_MAX_TOKENS,
            reasoning_effort="low",
            prompt_cache_key=PROMPT_CACHE_KEY,
        )

    def _upload_batch_file(self, content: bytes) -> str:
        boundary = uuid.uuid4().hex
        prefix = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="purpose"\r\n\r\n'
            "batch\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="scanovhweb.jsonl"\r\n'
            "Content-Type: application/jsonl\r\n\r\n"
        ).encode("utf-8")
        body = prefix + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
        raw = self._request_bytes(
            "POST",
            "/files",
            body,
            {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            return json.loads(raw.decode("utf-8"))["id"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
            raise RuntimeError("Réponse de téléversement Batch invalide") from exc

    def create_batch(self, requests: list[tuple[str, str, str]]) -> dict:
        if not self.enabled:
            raise self._configuration_error()
        if not self.supports_batch:
            raise RuntimeError("L’API Batch est réservée au provider Mistral")
        if not requests:
            raise ValueError("Aucun appel à ajouter au batch")
        self._usage["calls"] += len(requests)
        retry_without_reasoning = False
        while True:
            lines = []
            for custom_id, system_prompt, user_prompt in requests:
                payload = self._build_chat_payload(
                    system_prompt,
                    user_prompt,
                    max_tokens=ANALYSIS_MAX_TOKENS,
                    reasoning_effort=None if retry_without_reasoning else "low",
                    prompt_cache_key=PROMPT_CACHE_KEY,
                )
                payload.pop("temperature", None)
                lines.append(
                    json.dumps(
                        {"custom_id": custom_id, "body": payload},
                        ensure_ascii=False,
                    )
                )
            content = ("\n".join(lines) + "\n").encode("utf-8")
            try:
                file_id = self._upload_batch_file(content)
                return self._request_json(
                    "POST",
                    "/batch/jobs",
                    {
                        "input_files": [file_id],
                        "model": self.model,
                        "endpoint": "/v1/chat/completions",
                    },
                )
            except LLMAPIError as exc:
                if (
                    not retry_without_reasoning
                    and exc.status == 400
                    and self._is_reasoning_error(exc)
                ):
                    logger.warning(
                        "reasoning_effort refusé pour le batch %s ; nouvelle tentative sans ce paramètre",
                        self.model,
                    )
                    retry_without_reasoning = True
                    continue
                raise

    def create_variant_batch(
        self, reference: ReferenceConfig, variants: list[OfferVariant]
    ) -> dict:
        requests = []
        for variant in variants:
            system_prompt, user_prompt = self.variant_prompts(reference, variant)
            requests.append((variant.key, system_prompt, user_prompt))
        return self.create_batch(requests)

    def get_batch_job(self, job_id: str) -> dict:
        return self._request_json(
            "GET", f"/batch/jobs/{quote(job_id, safe='')}"
        )

    def download_batch_results(
        self, job: dict
    ) -> tuple[dict[str, str], list[str]]:
        output_file = job.get("output_file")
        if not output_file:
            raise RuntimeError("Le job Batch n'a pas de fichier de résultats")
        raw = self._request_bytes(
            "GET", f"/files/{quote(str(output_file), safe='')}/content"
        )
        analyses: dict[str, str] = {}
        warnings: list[str] = []
        for line in raw.decode("utf-8").splitlines():
            if not line.strip():
                continue
            result = json.loads(line)
            custom_id = str(result.get("custom_id", ""))
            response = result.get("response") or {}
            status = response.get("status_code")
            body = response.get("body") or {}
            if status != 200:
                warnings.append(f"Batch {custom_id}: HTTP {status}")
                continue
            try:
                content = self._content_text(
                    body["choices"][0]["message"]["content"]
                )
            except (KeyError, IndexError, TypeError) as exc:
                warnings.append(f"Batch {custom_id}: réponse invalide")
                continue
            analyses[custom_id] = content
            self._record_usage(body.get("usage"))
        return analyses, warnings
