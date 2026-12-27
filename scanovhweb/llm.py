import json
import os
import uuid
from urllib.request import Request, urlopen

from .disks import (
    disk_types_from_description,
    ensure_name_has_disk_criteria,
    normalize_disk_types,
)
from .models import Filters, OfferVariant, ReferenceConfig


class LLMClient:
    def __init__(self, env=None):
        env = env if env is not None else os.environ
        self.api_key = env.get("LLM_API_KEY", "")
        self.base_url = env.get("LLM_BASE_URL", "https://api.mistral.ai/v1").rstrip("/")
        self.model = env.get("LLM_MODEL", "mistral-large-latest")
        self.timeout = int(env.get("LLM_TIMEOUT", "60") or 60)

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def chat(self, system_prompt: str, user_prompt: str) -> str:
        if not self.enabled:
            raise RuntimeError("LLM_API_KEY manquant dans .env")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        }
        request = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urlopen(request, timeout=self.timeout) as response:
            data = json.load(response)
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
    def _extract_json(content: str) -> dict:
        start = content.find("{")
        end = content.rfind("}")
        if start < 0 or end < start:
            raise ValueError("Réponse LLM invalide")
        return json.loads(content[start : end + 1])

    def generate_filter(self, description: str) -> Filters:
        system_prompt = (
            "Tu génères des filtres de serveurs OVHcloud au format JSON. "
            "Champs : name (string), countries (liste de codes pays ISO 3166-1 alpha-2), "
            "cores (entier ou null), threads (entier ou null), "
            "max_price_ttc (nombre ou null), min_ram_gb (nombre ou null), "
            "disk_types (liste parmi SSD, NVME, SATA ou null), "
            "exclude_disk_types (liste parmi SSD, NVME, SATA ou null). "
            "Le nom doit mentionner tous les critères demandés, notamment les types de disques. "
            "Réponds uniquement avec le JSON."
        )
        content = self.chat(system_prompt, description)
        data = self._extract_json(content)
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
            value = data.get(key)
            return float(value) if value is not None else None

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
        return Filters(
            id=uuid.uuid4().hex,
            name=name,
            countries=countries,
            cores=optional_int("cores"),
            threads=optional_int("threads"),
            max_price_ttc=optional_float("max_price_ttc"),
            min_ram_gb=optional_float("min_ram_gb"),
            custom=True,
            disk_types=disk_types,
            exclude_disk_types=exclude_disk_types,
        )

    def analyze_variant(self, reference: ReferenceConfig, variant: OfferVariant) -> str:
        if variant.price_ttc is not None:
            price_text = f"{variant.price_ttc:.2f} € TTC/mois"
            delta = variant.price_ttc - reference.price_ttc
            delta_text = f"{delta:+.2f} €"
            if reference.price_ttc > 0:
                delta_percent_text = f"{delta / reference.price_ttc * 100:+.0f} %"
            else:
                delta_percent_text = "inconnu"
        else:
            price_text = "prix inconnu"
            delta_text = "inconnu"
            delta_percent_text = "inconnu"

        user_prompt = f"""Configuration de référence :
- {reference.cores} cœurs / {reference.threads} threads
- {reference.ram_gb} Go de RAM
- {reference.disks}
- CPU {reference.cpu_model}, fréquence {reference.cpu_frequency} GHz
- {reference.price_ttc:.2f} € TTC/mois

Variante OVHcloud :
- {variant.server}
- {variant.cores} cœurs / {variant.threads} threads
- {variant.ram} de RAM
- {variant.disks}
- CPU {variant.cpu_model}, fréquence {variant.cpu_frequency or 'non précisée'} GHz
- {price_text}, écart {delta_text}

Préferences de l'utilisateur : il veut surtout augmenter la RAM et le stockage,
accepter un peu moins de fréquence CPU.
Budget mensuel par rapport à la référence : +30 % est acceptable, +50 % est limite,
au-delà de +75 % c'est trop cher. Variation de cette variante : {delta_percent_text}.

Réponds en français en une phrase courte qui résume si cette variante est intéressante,
en mentionnant le prix et les bénéfices."""
        return self.chat(
            "Tu compares des configurations de serveurs dédiés et réponds en une phrase courte en français.",
            user_prompt,
        )
