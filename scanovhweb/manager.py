from datetime import datetime
from threading import Lock, Thread

from .models import Filters, ScanReport
from .notifier import EmailNotifier
from .ovh import OVHClient
from .storage import StateStore


class ScanManager:
    def __init__(
        self,
        store: StateStore,
        client: OVHClient,
        notifier: EmailNotifier,
    ):
        self.store = store
        self.client = client
        self.notifier = notifier
        self._lock = Lock()
        self._thread: Thread | None = None

    @property
    def scanning(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive())

    def start_scan(self, auto: bool = False) -> bool:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self.store.set_scan_progress("Scan en cours…")
            self._thread = Thread(target=self._run, args=(auto,), daemon=True)
            self._thread.start()
            return True

    def _run(self, auto: bool = False) -> None:
        try:
            variants, warnings = self.client.scan(
                Filters(), progress=self.store.set_scan_progress
            )
            previous_keys = self.store.previous_keys()
            current_keys = {variant.key for variant in variants}
            new_keys = current_keys - previous_keys

            if self.notifier.enabled and new_keys:
                new_variants = [
                    variant for variant in variants if variant.key in new_keys
                ]
                try:
                    self.notifier.send_new(new_variants)
                except Exception as exc:
                    warnings.append(f"Email : {exc}")

            report = ScanReport(
                scanned_at=datetime.now().astimezone().isoformat(),
                variants=variants,
                warnings=warnings,
                new_keys=sorted(new_keys),
                auto=auto,
            )
            self.store.save_scan(report.to_dict(), current_keys)
        except Exception as exc:
            self.store.set_error(str(exc))
