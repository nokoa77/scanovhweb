from datetime import datetime
from threading import Event, Thread

from .manager import ScanManager
from .models import ScanSchedule
from .storage import StateStore
from .timezone import get_timezone


class ScanScheduler:
    SLOT_HOURS = {9, 12, 15, 18}

    def __init__(
        self,
        manager: ScanManager,
        store: StateStore,
        interval: int = 60,
        tz=None,
    ):
        self.manager = manager
        self.store = store
        self.interval = interval
        self.tz = tz or get_timezone()
        self._stop = Event()
        self._thread: Thread | None = None

    @staticmethod
    def slot_for(
        now: datetime, schedule: ScanSchedule | None = None
    ) -> datetime | None:
        schedule = schedule or ScanSchedule()
        if not schedule.enabled or now.hour not in schedule.hours():
            return None
        slot = now.replace(minute=schedule.minute, second=0, microsecond=0)
        if now < slot:
            return None
        return slot

    @staticmethod
    def _same_slot(slot: datetime, value: str | None) -> bool:
        if not value:
            return False
        try:
            return datetime.fromisoformat(value) == slot
        except (TypeError, ValueError):
            return False

    def run(self) -> None:
        while not self._stop.is_set():
            schedule = self.store.scan_schedule()
            slot = self.slot_for(datetime.now(self.tz), schedule)
            if slot is not None and not self._same_slot(
                slot, self.store.last_auto_scan()
            ):
                started = self.manager.start_scan(auto=True)
                if started is not False:
                    self.store.set_last_auto_scan(slot.isoformat())
            self._stop.wait(self.interval)

    def start(self) -> None:
        self._thread = Thread(target=self.run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
