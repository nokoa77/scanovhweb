import tempfile
import unittest
from pathlib import Path

from scanovhweb.manager import ScanManager
from scanovhweb.notifier import EmailNotifier
from scanovhweb.storage import StateStore
from scanovhweb.web import render_dashboard


def make_variant() -> dict:
    return {
        "key": "rise|plan|fqn|gra",
        "server": "RISE-2",
        "cpu_model": "Intel Xeon E 2388G",
        "cores": 8,
        "threads": 16,
        "ram": "32 Go",
        "disks": "2 × 512 Go NVMe",
        "plan_code": "24rise02-v2",
        "configuration": "fqn",
        "location": "Gravelines",
        "availability": "1H-low",
        "price_ht": 64.99,
        "price_ttc": 77.99,
        "page_url": "https://eco.ovhcloud.com/fr/rise/rise-2/",
    }


class WebTests(unittest.TestCase):
    def test_dashboard_displays_ram_and_disk_variants(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_scan(
                {
                    "scanned_at": "now",
                    "variants": [make_variant()],
                    "warnings": [],
                    "new_keys": [],
                },
                set(),
            )
            notifier = EmailNotifier({})
            manager = ScanManager(store, client=None, notifier=notifier)
            dashboard = render_dashboard(store, manager, notifier)

            self.assertIn("<th>RAM</th>", dashboard)
            self.assertIn("<th>Disques</th>", dashboard)
            self.assertIn("32 Go", dashboard)
            self.assertIn("2 × 512 Go NVMe", dashboard)
            self.assertIn("77,99 €", dashboard)

    def test_scanning_dashboard_includes_status_polling(self):
        class FakeManager:
            scanning = True

        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.set_scan_progress("Vérification de RISE-2")
            notifier = EmailNotifier({})
            dashboard = render_dashboard(store, FakeManager(), notifier)

            self.assertIn("Scan en cours", dashboard)
            self.assertIn("Vérification de RISE-2", dashboard)
            self.assertIn("/api/status", dashboard)


    def test_dashboard_shows_history_and_default_filter(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            for scanned_at in ["first", "second"]:
                store.save_scan(
                    {
                        "scanned_at": scanned_at,
                        "variants": [],
                        "warnings": [],
                        "new_keys": [],
                        "auto": False,
                    },
                    set(),
                )
            notifier = EmailNotifier({})
            manager = ScanManager(store, client=None, notifier=notifier)
            dashboard = render_dashboard(store, manager, notifier)

            self.assertIn("filtre 8c/16t appliqué par défaut", dashboard)
            self.assertNotIn('action="/filters"', dashboard)
            self.assertLess(dashboard.index("second"), dashboard.index("first"))


if __name__ == "__main__":
    unittest.main()
