import re
from typing import Any

from .disks import disk_types_from_description

_NUMBER_PATTERN = r"\d+(?:[.,]\d+)?"
_CLAUSE_GAP = r'(?:,(?=\d)|[^,.!?;])*?'

_COUNTRY_PATTERNS = (
    (["FR"], r"\b(france|franç)"),
    (["DE"], r"\b(allemagne|allemand|allemande)"),
    (["GB"], r"\b(royaume[- ]uni|angleterre|britannique|uk|gb)\b"),
    (["PL"], r"\b(pologne|polonais|polonaise)\b"),
)


def optional_float(value) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return float(text.replace(",", "."))


def cpu_frequency_bounds(value: str) -> tuple[float | None, float | None]:
    numbers = re.findall(_NUMBER_PATTERN, str(value or ""))
    if not numbers:
        return None, None
    frequencies = [float(number.replace(",", ".")) for number in numbers]
    return min(frequencies), max(frequencies)


def cpu_frequency_matches(
    value: str, minimum: float | None, maximum: float | None
) -> bool:
    if minimum is None and maximum is None:
        return True
    low, high = cpu_frequency_bounds(value)
    if low is None or high is None:
        return False
    if minimum is not None and high < minimum:
        return False
    if maximum is not None and low > maximum:
        return False
    return True


def countries_from_description(description: str) -> list[str] | None:
    for countries, pattern in _COUNTRY_PATTERNS:
        if re.search(pattern, description, re.IGNORECASE):
            return countries
    return None


def _ram_criterion(description: str) -> tuple[str, float] | None:
    patterns = (
        rf"(?:ram|mémoire)\b{_CLAUSE_GAP}({_NUMBER_PATTERN})\s*(go|to|tb)",
        rf"({_NUMBER_PATTERN})\s*(go|to|tb)\s+(?:de\s+)?(?:la\s+)?(?:ram|mémoire)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, description, re.IGNORECASE)
        if not match:
            continue
        value = float(match.group(1).replace(",", "."))
        if match.group(2).lower() in {"to", "tb"}:
            value *= 1024
        key = (
            "max_ram_gb"
            if re.search(
                r"max|maximum|jusqu|au plus|inférieur",
                match.group(0),
                re.IGNORECASE,
            )
            else "min_ram_gb"
        )
        return key, value
    return None


def _price_criterion(description: str, kind: str) -> float | None:
    if kind == "installation":
        if re.search(r"installation[^.!?;]{0,30}gratuit", description, re.IGNORECASE):
            return 0.0
        patterns = (
            rf"(?:frais\s+d['’]installation|installation){_CLAUSE_GAP}({_NUMBER_PATTERN})\s*€",
            rf"({_NUMBER_PATTERN})\s*€{_CLAUSE_GAP}(?:frais\s+d['’]installation|installation)",
        )
    else:
        patterns = (
            rf"(?:loyer(?:\s+récurrent)?|prix\s+récurrent|location){_CLAUSE_GAP}({_NUMBER_PATTERN})\s*€",
            rf"({_NUMBER_PATTERN})\s*€{_CLAUSE_GAP}(?:loyer|prix\s+récurrent|location)",
        )
    for pattern in patterns:
        match = re.search(pattern, description, re.IGNORECASE)
        if match:
            return float(match.group(1).replace(",", "."))
    return None


def _cpu_criterion(description: str) -> dict[str, float]:
    section_match = re.search(
        r"(?:cpu|processeur|fréquence)([^.!?;]*)", description, re.IGNORECASE
    )
    section = section_match.group(1) if section_match else description
    frequency_range = re.search(
        rf"({_NUMBER_PATTERN})\s*(?:-|–|à)\s*({_NUMBER_PATTERN})\s*ghz",
        section,
        re.IGNORECASE,
    )
    if frequency_range:
        return {
            "min_cpu_frequency_ghz": float(
                frequency_range.group(1).replace(",", ".")
            ),
            "max_cpu_frequency_ghz": float(
                frequency_range.group(2).replace(",", ".")
            ),
        }
    frequency = re.search(
        rf"({_NUMBER_PATTERN})\s*ghz", section, re.IGNORECASE
    )
    if not frequency:
        return {}
    value = float(frequency.group(1).replace(",", "."))
    if re.search(
        r"max|maximum|jusqu|au plus|inférieur", section, re.IGNORECASE
    ):
        return {"max_cpu_frequency_ghz": value}
    return {"min_cpu_frequency_ghz": value}


def parse_description_criteria(description: str) -> dict[str, Any]:
    criteria: dict[str, Any] = {}
    countries = countries_from_description(description)
    if countries:
        criteria["countries"] = countries
    disk_types, exclude_disk_types = disk_types_from_description(description)
    if disk_types:
        criteria["disk_types"] = disk_types
    if exclude_disk_types:
        criteria["exclude_disk_types"] = exclude_disk_types
    cores = re.search(r"(\d+)\s*(?:c|cœur|coeur)", description, re.IGNORECASE)
    threads = re.search(r"(\d+)\s*(?:t|threads?)\b", description, re.IGNORECASE)
    if cores:
        criteria["cores"] = int(cores.group(1))
    if threads:
        criteria["threads"] = int(threads.group(1))
    ram = _ram_criterion(description)
    if ram:
        criteria[ram[0]] = ram[1]
    criteria.update(_cpu_criterion(description))
    installation = _price_criterion(description, "installation")
    if installation is not None:
        criteria["max_installation_ttc"] = installation
    recurring = _price_criterion(description, "recurring")
    if recurring is not None:
        criteria["max_recurring_price_ttc"] = recurring
    return criteria
