from datetime import datetime
from threading import Event, Thread

from .manager import ScanManager
from .storage import StateStore


class ScanScheduler:
    SLOT_HOURS = {9, 12, 15, 18}

    def __init__(
        self,
        manager: ScanManager,
        store: StateStore,
        interval: int = 60,
    ):
        self.manager = manager
        self.store = store
        self.interval = interval
        self._stop = Event()
        self._thread: Thread | None = None

    @classmethod
    def slot_for(cls, now: datetime) -> datetime | None:
        if now.hour not in cls.SLOT_HOURS:
            return None
        return now.replace(minute=0, second=0, microsecond=0)

    def run(self) -> None:
        while not self._stop.is_set():
            slot = self.slot_for(datetime.now().astimezone())
            if slot is not None and slot.isoformat() != self.store.last_auto_scan():
                self.store.set_last_auto_scan(slot.isoformat())
                self.manager.start_scan(auto=True)
            self._stop.wait(self.interval)

    def start(self) -> None:
        self._thread = Thread(target=self.run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
