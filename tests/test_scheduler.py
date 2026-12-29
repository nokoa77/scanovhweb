import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scanovhweb.models import ScanSchedule
from scanovhweb.scheduler import ScanScheduler


class SchedulerTests(unittest.TestCase):
    def test_schedule_slots(self):
        self.assertEqual(
            ScanScheduler.slot_for(datetime(2026, 1, 1, 9, 30)).hour, 9
        )
        self.assertEqual(
            ScanScheduler.slot_for(datetime(2026, 1, 1, 12, 59)).hour, 12
        )
        self.assertEqual(
            ScanScheduler.slot_for(datetime(2026, 1, 1, 18, 0)).hour, 18
        )
        self.assertIsNone(ScanScheduler.slot_for(datetime(2026, 1, 1, 10, 0)))
        self.assertIsNone(ScanScheduler.slot_for(datetime(2026, 1, 1, 19, 0)))

    def test_custom_hourly_schedule_with_minute(self):
        schedule = ScanSchedule(
            start_hour=0, end_hour=23, interval_hours=1, minute=32
        )
        self.assertEqual(len(schedule.hours()), 24)
        slot = ScanScheduler.slot_for(datetime(2026, 1, 1, 10, 32), schedule)
        self.assertEqual((slot.hour, slot.minute), (10, 32))
        self.assertIsNone(ScanScheduler.slot_for(datetime(2026, 1, 1, 10, 31), schedule))
        self.assertEqual(
            ScanScheduler.slot_for(datetime(2026, 1, 1, 10, 45), schedule).minute,
            32,
        )

    def test_disabled_schedule_and_validation(self):
        schedule = ScanSchedule(enabled=False)
        self.assertIsNone(ScanScheduler.slot_for(datetime(2026, 1, 1, 9, 0), schedule))
        with self.assertRaises(ValueError):
            ScanSchedule(start_hour=20, end_hour=8)
        with self.assertRaises(ValueError):
            ScanSchedule(minute=60)

    def test_failed_start_does_not_consume_schedule_slot(self):
        class Manager:
            def start_scan(self, auto=False):
                scheduler._stop.set()
                return False

        class Store:
            def __init__(self):
                self.writes = []

            def scan_schedule(self):
                return ScanSchedule(
                    start_hour=0, end_hour=23, interval_hours=1, minute=32
                )

            def last_auto_scan(self):
                return None

            def set_last_auto_scan(self, value):
                self.writes.append(value)

        store = Store()
        scheduler = ScanScheduler(Manager(), store, interval=0, tz=ZoneInfo("UTC"))
        with patch("scanovhweb.scheduler.datetime") as datetime_mock:
            datetime_mock.now.return_value = datetime(
                2026, 1, 1, 10, 32, tzinfo=ZoneInfo("UTC")
            )
            scheduler.run()

        self.assertEqual(store.writes, [])

    def test_same_slot_compares_instants_across_timezones(self):
        slot = datetime(2026, 1, 1, 9, tzinfo=ZoneInfo("Europe/Paris"))
        self.assertTrue(
            ScanScheduler._same_slot(slot, "2026-01-01T08:00:00+00:00")
        )
        self.assertFalse(
            ScanScheduler._same_slot(slot, "2026-01-01T09:00:00+00:00")
        )

    def test_second_pass_has_independent_slots(self):
        schedule = ScanSchedule(
            enabled=False,
            second_enabled=True,
            second_start_hour=10,
            second_end_hour=10,
            second_interval_hours=1,
            second_minute=32,
        )
        self.assertIsNone(
            ScanScheduler.slot_for(datetime(2026, 1, 1, 10, 32), schedule)
        )
        slot = ScanScheduler.slot_for(
            datetime(2026, 1, 1, 10, 32), schedule, pass_number=2
        )
        self.assertEqual((slot.hour, slot.minute), (10, 32))
        self.assertIsNone(
            ScanScheduler.slot_for(
                datetime(2026, 1, 1, 10, 31), schedule, pass_number=2
            )
        )

    def test_overlapping_passes_share_one_scan(self):
        class Manager:
            def __init__(self):
                self.calls = 0

            def start_scan(self, auto=False):
                self.calls += 1
                scheduler._stop.set()
                return True

        class Store:
            def __init__(self):
                self.first_writes = []
                self.second_writes = []

            def scan_schedule(self):
                return ScanSchedule(
                    enabled=True,
                    start_hour=10,
                    end_hour=10,
                    interval_hours=1,
                    minute=32,
                    second_enabled=True,
                    second_start_hour=10,
                    second_end_hour=10,
                    second_interval_hours=1,
                    second_minute=32,
                )

            def last_auto_scan(self):
                return None

            def set_last_auto_scan(self, value):
                self.first_writes.append(value)

            def last_auto_scan_second(self):
                return None

            def set_last_auto_scan_second(self, value):
                self.second_writes.append(value)

        manager = Manager()
        store = Store()
        scheduler = ScanScheduler(manager, store, interval=0, tz=ZoneInfo("UTC"))
        with patch("scanovhweb.scheduler.datetime") as datetime_mock:
            datetime_mock.now.return_value = datetime(
                2026, 1, 1, 10, 32, tzinfo=ZoneInfo("UTC")
            )
            scheduler.run()

        self.assertEqual(manager.calls, 1)
        self.assertEqual(len(store.first_writes), 1)
        self.assertEqual(len(store.second_writes), 1)


if __name__ == "__main__":
    unittest.main()
