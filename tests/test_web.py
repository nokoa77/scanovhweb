import tempfile
import unittest
from pathlib import Path

from scanovhweb.manager import ScanManager
from scanovhweb.notifier import EmailNotifier
from scanovhweb.storage import StateStore
from scanovhweb.web import render_dashboard


class WebTests(unittest.TestCase):
    def test_dashboard_displays_ram_and_disk_variants(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            variant = {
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
            store.save_scan(
                {
                    "scanned_at": "now",
                    "variants": [variant],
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


if __name__ == "__main__":
    unittest.main()
