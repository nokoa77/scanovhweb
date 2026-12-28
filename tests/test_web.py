import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scanovhweb.manager import ScanManager
from scanovhweb.models import ScanSchedule
from scanovhweb.notifier import EmailNotifier
from scanovhweb.storage import StateStore
from scanovhweb.web import (
    _format_scan_date,
    render_archives,
    render_dashboard,
    render_scan_detail,
)


def make_variant() -> dict:
    return {
        "key": "rise|plan|fqn|gra",
        "server": "RISE-2",
        "cpu_model": "Intel Xeon E 2388G",
        "cpu_frequency": "3,2-4,6",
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
        "llm_analysis": "Ce serveur est intéressant.",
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
            self.assertIn('data-label="Serveur"', dashboard)
            self.assertIn("<th>Disques</th>", dashboard)
            self.assertIn("32 Go", dashboard)
            self.assertIn("2 × 512 Go NVMe", dashboard)
            self.assertIn("77,99 €", dashboard)
            self.assertIn("Analyse LLM", dashboard)
            self.assertIn("Ce serveur est intéressant.", dashboard)
            self.assertIn("<th>CPU base</th>", dashboard)
            self.assertIn("<th>CPU max</th>", dashboard)
            self.assertIn("3,2 GHz", dashboard)
            self.assertIn("4,6 GHz", dashboard)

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
            self.assertIn("progressElement.textContent", dashboard)

    def test_dashboard_has_schedule_form_and_mobile_styles(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_scan_schedule(
                ScanSchedule(
                    start_hour=0, end_hour=23, interval_hours=1, minute=32
                )
            )
            notifier = EmailNotifier({})
            manager = ScanManager(store, client=None, notifier=notifier)

            dashboard = render_dashboard(store, manager, notifier)

            self.assertIn('action="/schedule"', dashboard)
            self.assertIn('name="start_hour"', dashboard)
            self.assertIn('name="end_hour"', dashboard)
            self.assertIn('name="interval_hours"', dashboard)
            self.assertIn('name="minute"', dashboard)
            self.assertIn('value="32"', dashboard)
            self.assertIn("Toutes les heures", dashboard)
            self.assertIn("@media(max-width:700px)", dashboard)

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

            self.assertIn("France + 8c/16t", dashboard)
            self.assertIn("Tous les serveurs France", dashboard)
            self.assertIn('action="/filters/select"', dashboard)
            self.assertLess(dashboard.index("second"), dashboard.index("first"))

    def test_scan_date_uses_paris_timezone_and_has_no_seconds(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_scan(
                {
                    "scanned_at": "2026-12-25T23:21:59.123456+00:00",
                    "auto": False,
                    "identical": False,
                    "variants": [],
                    "warnings": [],
                    "new_keys": [],
                },
                set(),
            )
            notifier = EmailNotifier({})
            manager = ScanManager(store, client=None, notifier=notifier)
            dashboard = render_dashboard(store, manager, notifier)

            self.assertIn("2026-12-26 00:21", dashboard)
            self.assertNotIn("23:21:59", dashboard)
            self.assertIn("fuseau Europe/Paris", dashboard)

    def test_scan_date_uses_configured_timezone(self):
        value = "2026-07-01T10:00:00+00:00"
        with patch.dict("os.environ", {"APP_TIMEZONE": "Europe/Paris"}):
            self.assertEqual(_format_scan_date(value), "2026-07-01 12:00")
        with patch.dict("os.environ", {"APP_TIMEZONE": "UTC"}):
            self.assertEqual(_format_scan_date(value), "2026-07-01 10:00")

    def test_identical_scan_and_archives(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            variant = make_variant()
            store.save_scan(
                {
                    "scanned_at": "first",
                    "auto": False,
                    "identical": False,
                    "variants": [variant],
                    "warnings": [],
                    "new_keys": [],
                },
                {variant["key"]},
            )
            store.save_scan(
                {
                    "scanned_at": "second",
                    "auto": False,
                    "identical": True,
                    "variants": [variant],
                    "warnings": [],
                    "new_keys": [],
                },
                {variant["key"]},
            )
            notifier = EmailNotifier({})
            manager = ScanManager(store, client=None, notifier=notifier)
            dashboard = render_dashboard(store, manager, notifier)

            self.assertIn("ISO", dashboard)
            self.assertIn("/scans/1", dashboard)
            archives = render_archives(store)
            self.assertIn("Archives des scans", archives)
            self.assertIn("/scans/0", archives)
            detail = render_scan_detail(store, 1)
            self.assertIn("RISE-2", detail)

    def test_homepage_limits_history_to_ten_scans(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            for index in range(12):
                store.save_scan(
                    {
                        "scanned_at": f"scan-{index}",
                        "auto": False,
                        "identical": False,
                        "variants": [],
                        "warnings": [],
                        "new_keys": [],
                    },
                    set(),
                )
            notifier = EmailNotifier({})
            manager = ScanManager(store, client=None, notifier=notifier)
            dashboard = render_dashboard(store, manager, notifier)

            self.assertIn("scan-11", dashboard)
            self.assertNotIn("scan-0", dashboard)
            self.assertIn("/archives", dashboard)
            self.assertIn("scan-0", render_archives(store))


if __name__ == "__main__":
    unittest.main()
