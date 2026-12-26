import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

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

    def test_same_slot_compares_instants_across_timezones(self):
        slot = datetime(2026, 1, 1, 9, tzinfo=ZoneInfo("Europe/Paris"))
        self.assertTrue(
            ScanScheduler._same_slot(slot, "2026-01-01T08:00:00+00:00")
        )
        self.assertFalse(
            ScanScheduler._same_slot(slot, "2026-01-01T09:00:00+00:00")
        )


if __name__ == "__main__":
    unittest.main()
