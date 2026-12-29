import tempfile
import unittest
from pathlib import Path

from scanovhweb.models import EmailSettings, Filters, ReferenceConfig, ScanSchedule
from scanovhweb.storage import StateStore


class StorageTests(unittest.TestCase):
    def test_defaults_and_persistence(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "state.json"
            store = StateStore(path)
            self.assertEqual(store.reference().price_ttc, 42.76)
            self.assertEqual(store.active_filter().id, "france_8_16")

            reference = ReferenceConfig(
                cores=8,
                threads=16,
                ram_gb=64,
                disks="4x960 SSD NVMe",
                cpu_frequency="3,2-4,6",
                cpu_model="Xeon-E 2388G",
                price_ttc=77.99,
            )
            store.save_reference(reference)
            custom_filter = Filters(
                id="de",
                name="Serveurs en Allemagne",
                countries=["DE"],
                cores=None,
                threads=None,
                custom=True,
                disk_types=["SSD", "NVME"],
                exclude_disk_types=["SATA"],
                min_cpu_frequency_ghz=4.0,
                max_ram_gb=128.0,
                max_installation_ttc=100.0,
                max_recurring_price_ttc=80.0,
            )
            store.save_custom_filter(custom_filter)
            store.set_active_filter("de")
            store.save_scan(
                {
                    "scanned_at": "now",
                    "variants": [],
                    "warnings": [],
                    "new_keys": [],
                },
                {"a", "b"},
            )
            store.save_scan(
                {
                    "scanned_at": "later",
                    "variants": [],
                    "warnings": [],
                    "new_keys": [],
                },
                {"a", "b"},
            )
            store.set_last_auto_scan("2026-01-01T12:00:00+00:00")
            store.set_scan_progress("Vérification de RISE-2")

            reloaded = StateStore(path)
            self.assertEqual(reloaded.reference().ram_gb, 64)
            self.assertEqual(reloaded.reference().price_ttc, 77.99)
            self.assertEqual(reloaded.active_filter().name, "Serveurs en Allemagne")
            self.assertEqual(reloaded.custom_filters()[0].countries, ["DE"])
            self.assertEqual(reloaded.custom_filters()[0].disk_types, ["SSD", "NVME"])
            self.assertEqual(
                reloaded.custom_filters()[0].exclude_disk_types, ["SATA"]
            )
            self.assertEqual(
                reloaded.custom_filters()[0].min_cpu_frequency_ghz, 4.0
            )
            self.assertEqual(reloaded.custom_filters()[0].max_ram_gb, 128.0)
            self.assertEqual(
                reloaded.custom_filters()[0].max_installation_ttc, 100.0
            )
            self.assertEqual(
                reloaded.custom_filters()[0].max_recurring_price_ttc, 80.0
            )
            self.assertEqual(reloaded.previous_keys(), {"a", "b"})
            self.assertEqual(
                reloaded.last_auto_scan(), "2026-01-01T12:00:00+00:00"
            )
            self.assertEqual(reloaded.scan_progress(), "Vérification de RISE-2")
            self.assertEqual(len(reloaded.scan_history()), 2)
            self.assertEqual(reloaded.scan_history()[0]["scanned_at"], "now")
            self.assertEqual(reloaded.scan_history()[1]["scanned_at"], "later")
            self.assertEqual(reloaded.report()["scanned_at"], "later")

    def test_scan_schedule_persistence(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "state.json"
            store = StateStore(path)
            store.save_scan_schedule(
                ScanSchedule(
                    start_hour=0, end_hour=23, interval_hours=1, minute=32
                )
            )

            reloaded = StateStore(path)
            schedule = reloaded.scan_schedule()
            self.assertTrue(schedule.enabled)
            self.assertEqual(schedule.start_hour, 0)
            self.assertEqual(schedule.end_hour, 23)
            self.assertEqual(schedule.interval_hours, 1)
            self.assertEqual(schedule.minute, 32)

    def test_preferences_second_schedule_and_filter_deletion_persist(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "state.json"
            store = StateStore(path)
            self.assertEqual(store.reference().server_preferences, "")
            store.save_reference(
                ReferenceConfig(
                    price_ttc=100.0,
                    installation_ttc=25.0,
                    server_preferences="CPU rapide et RAM généreuse.",
                )
            )
            store.save_email_settings(
                EmailSettings(
                    enabled=True,
                    to_address="alertes@example.com",
                    auto_enabled=False,
                    manual_enabled=False,
                )
            )
            store.save_scan_schedule(
                ScanSchedule(
                    second_enabled=True,
                    second_start_hour=20,
                    second_end_hour=22,
                    second_interval_hours=2,
                    second_minute=15,
                )
            )
            custom_filter = Filters(
                id="custom", name="Personnalisé", custom=True, countries=["FR"]
            )
            store.save_custom_filter(custom_filter)
            store.set_active_filter("custom")
            store.set_last_auto_scan_second("2026-01-01T20:15:00+00:00")

            reloaded = StateStore(path)
            self.assertEqual(
                reloaded.reference().server_preferences,
                "CPU rapide et RAM généreuse.",
            )
            self.assertEqual(reloaded.reference().installation_ttc, 25.0)
            email_settings = reloaded.email_settings()
            self.assertTrue(email_settings.enabled)
            self.assertEqual(email_settings.to_address, "alertes@example.com")
            self.assertFalse(email_settings.auto_enabled)
            self.assertFalse(email_settings.manual_enabled)
            self.assertTrue(reloaded.scan_schedule().second_enabled)
            self.assertEqual(reloaded.scan_schedule().second_minute, 15)
            self.assertEqual(
                reloaded.last_auto_scan_second(), "2026-01-01T20:15:00+00:00"
            )
            reloaded.delete_custom_filter("custom")
            self.assertEqual(reloaded.custom_filters(), [])
            self.assertEqual(reloaded.active_filter().id, "france_8_16")


if __name__ == "__main__":
    unittest.main()
