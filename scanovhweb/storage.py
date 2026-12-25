import json
from pathlib import Path
from threading import RLock

from .models import Filters, ReferenceConfig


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

    def filters(self) -> Filters:
        with self._lock:
            return Filters.from_dict(self.data["filters"])

    def save_filters(self, filters: Filters) -> None:
        with self._lock:
            self.data["filters"] = filters.to_dict()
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
