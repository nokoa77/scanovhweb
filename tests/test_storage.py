import tempfile
import unittest
from pathlib import Path

from scanovhweb.models import Filters, ReferenceConfig
from scanovhweb.storage import StateStore


class StorageTests(unittest.TestCase):
    def test_defaults_and_persistence(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "state.json"
            store = StateStore(path)
            self.assertEqual(store.reference().price_ttc, 42.76)
            self.assertTrue(store.filters().cores_8_16)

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
            store.save_filters(Filters(cores_8_16=False, under_60=True))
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
            self.assertTrue(reloaded.filters().under_60)
            self.assertFalse(reloaded.filters().cores_8_16)
            self.assertEqual(reloaded.previous_keys(), {"a", "b"})
            self.assertEqual(
                reloaded.last_auto_scan(), "2026-01-01T12:00:00+00:00"
            )
            self.assertEqual(reloaded.scan_progress(), "Vérification de RISE-2")
            self.assertEqual(len(reloaded.scan_history()), 2)
            self.assertEqual(reloaded.scan_history()[0]["scanned_at"], "now")
            self.assertEqual(reloaded.scan_history()[1]["scanned_at"], "later")
            self.assertEqual(reloaded.report()["scanned_at"], "later")


if __name__ == "__main__":
    unittest.main()
