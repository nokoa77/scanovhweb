import re

DISK_TYPE_LABELS = {"SSD": "SSD", "NVME": "NVMe", "SATA": "SATA"}
_DISK_TYPE_ALIASES = {"SA": "SATA"}
_DISK_TYPE_RE = re.compile(r"(?<![a-z])(nvme|ssd|sata|sa)(?![a-z])", re.IGNORECASE)
_DESCRIPTION_EXCLUSION_RE = re.compile(
    r"\b(?:pas|sans|hors|sauf|exclu\w*)\b[^.!?;]*?\b(ssd|nvme|sata)\b",
    re.IGNORECASE,
)
_DESCRIPTION_TYPE_RE = re.compile(r"\b(ssd|nvme|sata)\b", re.IGNORECASE)
_LIST_SEPARATOR_RE = re.compile(r"[,;/]|\s+(?:et|ou)\s+", re.IGNORECASE)


def normalize_disk_type(value: str) -> str:
    normalized = str(value).strip().upper().replace("-", "").replace("_", "")
    normalized = _DISK_TYPE_ALIASES.get(normalized, normalized)
    if normalized not in DISK_TYPE_LABELS:
        raise ValueError(f"Type de disque inconnu : {value}")
    return normalized


def normalize_disk_types(values) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set)):
        raise ValueError("Les types de disques doivent être une liste")

    items = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Les types de disques doivent être des textes")
        items.extend(part for part in _LIST_SEPARATOR_RE.split(value) if part.strip())

    result = []
    for value in items:
        normalized = normalize_disk_type(value)
        if normalized not in result:
            result.append(normalized)
    return result


def _disk_types_in_text(value: str) -> set[str]:
    return {
        normalize_disk_type(match.group(1))
        for match in _DISK_TYPE_RE.finditer(value or "")
    }


def disk_types_from_fqn(fqn: str) -> set[str]:
    return _disk_types_in_text(fqn)


def disk_types_from_text(value: str) -> set[str]:
    return _disk_types_in_text(value)


def _ordered_disk_types(values: set[str]) -> list[str]:
    return [disk_type for disk_type in DISK_TYPE_LABELS if disk_type in values]


def disk_types_from_description(description: str) -> tuple[list[str], list[str]]:
    excluded = {
        normalize_disk_type(match.group(1))
        for match in _DESCRIPTION_EXCLUSION_RE.finditer(description or "")
    }
    included = {
        normalize_disk_type(match.group(1))
        for match in _DESCRIPTION_TYPE_RE.finditer(description or "")
    }
    included -= excluded
    return _ordered_disk_types(included), _ordered_disk_types(excluded)


def disk_types_match(actual, included, excluded) -> bool:
    if isinstance(actual, str):
        actual = [actual]
    actual_types = {normalize_disk_type(str(value)) for value in (actual or set())}
    included_types = set(normalize_disk_types(included))
    excluded_types = set(normalize_disk_types(excluded))
    if actual_types & excluded_types:
        return False
    return not included_types or bool(actual_types & included_types)


def format_disk_criteria(included, excluded) -> str:
    included = normalize_disk_types(included)
    excluded = normalize_disk_types(excluded)
    parts = []
    if included:
        parts.append("/".join(DISK_TYPE_LABELS[value] for value in included))
    if excluded:
        parts.append("hors " + "/".join(DISK_TYPE_LABELS[value] for value in excluded))
    return ", ".join(parts)


def ensure_name_has_disk_criteria(name: str, included, excluded) -> str:
    included = normalize_disk_types(included)
    excluded = normalize_disk_types(excluded)
    criteria = format_disk_criteria(included, excluded)
    if not criteria:
        return name
    labels = [DISK_TYPE_LABELS[value] for value in included + excluded]
    if all(label.lower() in name.lower() for label in labels):
        return name
    return f"{name} — {criteria}"
