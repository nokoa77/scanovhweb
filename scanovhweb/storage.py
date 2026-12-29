import json
from pathlib import Path
from threading import RLock

from .models import EmailSettings, Filters, ReferenceConfig, ScanSchedule


class StateStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = RLock()
        self.data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            with self.path.open(encoding="utf-8") as handle:
                data = json.load(handle)
            if "scan_history" not in data:
                data["scan_history"] = [data["report"]] if data.get("report") else []
            data.setdefault("custom_filters", [])
            data.setdefault("active_filter_id", "france_8_16")
            data.setdefault("llm_analysis_cache", {})
            data.setdefault("scan_schedule", ScanSchedule().to_dict())
            data.setdefault("email_settings", EmailSettings().to_dict())
            data.setdefault("last_auto_scan_second", None)
            return data
        return {
            "reference": ReferenceConfig().to_dict(),
            "filters": Filters().to_dict(),
            "report": None,
            "scan_history": [],
            "previous_keys": [],
            "last_auto_scan": None,
            "last_error": None,
            "scan_progress": None,
            "custom_filters": [],
            "active_filter_id": "france_8_16",
            "llm_analysis_cache": {},
            "scan_schedule": ScanSchedule().to_dict(),
            "email_settings": EmailSettings().to_dict(),
            "last_auto_scan_second": None,
        }

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(self.path)

    def reference(self) -> ReferenceConfig:
        with self._lock:
            return ReferenceConfig.from_dict(self.data["reference"])

    def save_reference(self, reference: ReferenceConfig) -> None:
        with self._lock:
            self.data["reference"] = reference.to_dict()
            self._write()

    def email_settings(self) -> EmailSettings:
        with self._lock:
            return EmailSettings.from_dict(self.data.get("email_settings", {}))

    def save_email_settings(self, settings: EmailSettings) -> None:
        with self._lock:
            self.data["email_settings"] = settings.to_dict()
            self._write()

    def filters(self) -> Filters:
        with self._lock:
            return Filters.from_dict(self.data["filters"])

    def save_filters(self, filters: Filters) -> None:
        with self._lock:
            self.data["filters"] = filters.to_dict()
            self._write()

    def custom_filters(self) -> list[Filters]:
        with self._lock:
            return [Filters.from_dict(item) for item in self.data.get("custom_filters", [])]

    def save_custom_filter(self, filter: Filters) -> None:
        with self._lock:
            filters = self.data.setdefault("custom_filters", [])
            if len(filters) >= 5 and not any(item.get("id") == filter.id for item in filters):
                raise ValueError("5 filtres personnalisés maximum")
            filters[:] = [item for item in filters if item.get("id") != filter.id]
            filters.append(filter.to_dict())
            self._write()

    def delete_custom_filter(self, filter_id: str) -> None:
        with self._lock:
            filters = self.data.setdefault("custom_filters", [])
            if not any(item.get("id") == filter_id for item in filters):
                raise ValueError("Filtre personnalisé introuvable")
            filters[:] = [item for item in filters if item.get("id") != filter_id]
            if self.data.get("active_filter_id") == filter_id:
                self.data["active_filter_id"] = "france_8_16"
            self._write()

    def active_filter(self) -> Filters:
        with self._lock:
            active_id = self.data.get("active_filter_id", "france_8_16")
            if active_id == "france_8_16":
                return Filters.france_8_16()
            if active_id == "france_all":
                return Filters.france_all()
            for item in self.data.get("custom_filters", []):
                if item.get("id") == active_id:
                    return Filters.from_dict(item)
            return Filters.france_8_16()

    def set_active_filter(self, filter_id: str) -> None:
        with self._lock:
            self.data["active_filter_id"] = filter_id
            self._write()

    def report(self) -> dict | None:
        with self._lock:
            return self.data.get("report")

    def scan_history(self) -> list[dict]:
        with self._lock:
            return list(self.data.get("scan_history", []))

    def save_scan(self, report: dict, current_keys: set[str]) -> None:
        with self._lock:
            self.data.setdefault("scan_history", []).append(report)
            self.data["report"] = report
            self.data["previous_keys"] = sorted(current_keys)
            self.data["last_error"] = None
            self.data["scan_progress"] = None
            self._write()

    def previous_keys(self) -> set[str]:
        with self._lock:
            return set(self.data.get("previous_keys", []))

    def last_auto_scan(self) -> str | None:
        with self._lock:
            return self.data.get("last_auto_scan")

    def set_last_auto_scan(self, value: str) -> None:
        with self._lock:
            self.data["last_auto_scan"] = value
            self._write()

    def last_auto_scan_second(self) -> str | None:
        with self._lock:
            return self.data.get("last_auto_scan_second")

    def set_last_auto_scan_second(self, value: str) -> None:
        with self._lock:
            self.data["last_auto_scan_second"] = value
            self._write()

    def scan_schedule(self) -> ScanSchedule:
        with self._lock:
            return ScanSchedule.from_dict(self.data.get("scan_schedule", {}))

    def save_scan_schedule(self, schedule: ScanSchedule) -> None:
        with self._lock:
            self.data["scan_schedule"] = schedule.to_dict()
            self._write()

    def last_error(self) -> str | None:
        with self._lock:
            return self.data.get("last_error")

    def set_error(self, message: str | None) -> None:
        with self._lock:
            self.data["last_error"] = message
            self.data["scan_progress"] = None
            self._write()

    def scan_progress(self) -> str | None:
        with self._lock:
            return self.data.get("scan_progress")

    def set_scan_progress(self, message: str | None) -> None:
        with self._lock:
            self.data["scan_progress"] = message
            self._write()

    def llm_analysis_cache(self) -> dict:
        with self._lock:
            return dict(self.data.get("llm_analysis_cache", {}))

    def save_llm_analysis_cache(self, cache: dict) -> None:
        with self._lock:
            self.data["llm_analysis_cache"] = cache
            self._write()
