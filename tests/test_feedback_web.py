import tempfile
import unittest
from pathlib import Path

from scanovhweb.manager import ScanManager
from scanovhweb.models import Filters, ReferenceConfig, ScanSchedule
from scanovhweb.notifier import EmailNotifier
from scanovhweb.storage import StateStore
from scanovhweb.web import render_archives, render_dashboard


def variant(price=77.99):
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
        "price_ttc": price,
        "installation_ht": 64.99,
        "installation_ttc": 77.99,
        "page_url": "https://eco.ovhcloud.com/fr/rise/rise-2/",
        "llm_analysis": "Intéressant.",
    }


class FeedbackWebTests(unittest.TestCase):
    def make_store(self, temporary):
        return StateStore(Path(temporary) / "state.json")

    def save_scan(self, store, scanned_at, identical=False, price=77.99):
        report = {
            "scanned_at": scanned_at,
            "auto": False,
            "identical": identical,
            "variants": [variant(price)],
            "warnings": [],
            "new_keys": [],
        }
        store.save_scan(report, {report["variants"][0]["key"]})

    def test_archives_are_reverse_order_with_chronological_numbering_and_best_price(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.make_store(temporary)
            self.save_scan(store, "first", price=100.0)
            self.save_scan(store, "second", identical=True, price=80.0)

            archives = render_archives(store)

            self.assertLess(archives.index("second"), archives.index("first"))
            self.assertLess(
                archives.index('<td data-label="#">2</td>'),
                archives.index('<td data-label="#">1</td>'),
            )
            self.assertIn("Meilleure offre", archives)
            self.assertIn("80,00 €", archives)
            self.assertIn('href="/scans/1"', archives)
            self.assertIn('href="/scans/0"', archives)

    def test_iso_and_home_link_to_full_results_and_ovh(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.make_store(temporary)
            self.save_scan(store, "full")
            self.save_scan(store, "iso", identical=True)
            manager = ScanManager(store, client=None, notifier=EmailNotifier({}))

            dashboard = render_dashboard(store, manager, EmailNotifier({}))
            home = dashboard.split('<section class="screen screen-reglages"', 1)[0]
            results = dashboard.split('<section class="screen screen-resultats"', 1)[1]

            self.assertIn("Ouvrir la meilleure offre chez OVH", home)
            self.assertIn('href="https://eco.ovhcloud.com/fr/rise/rise-2/"', home)
            self.assertIn("Voir les derniers résultats complets", home)
            self.assertIn('href="/scans/0"', home)
            self.assertNotIn('href="/scans/1"', home)
            self.assertIn("Résultats — iso", results)
            self.assertIn("RISE-2", results)
            self.assertNotIn("<strong>ISO</strong> —", results)
            self.assertIn("<strong>77,99 €</strong><small>TTC/mois</small>", results)

    def test_navigation_icons_logout_and_scan_used_reminder(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.make_store(temporary)
            self.save_scan(store, "2026-01-01T10:00:00+00:00")
            manager = ScanManager(store, client=None, notifier=EmailNotifier({}))

            dashboard = render_dashboard(store, manager, EmailNotifier({}))

            self.assertIn("Scan utilisé", dashboard)
            self.assertIn("2026-01-01 11:00", dashboard)
            self.assertIn("manuel", dashboard)
            for icon in ("⌂", "▦", "◷", "⚙", "▤", "↪"):
                self.assertIn(icon, dashboard)
            self.assertIn('href="/archives"', dashboard)
            self.assertIn("nav-logout", dashboard)
            self.assertIn("#ff8a80", dashboard)
            self.assertIn("https://ko-fi.com/nokoa77", dashboard)
            self.assertIn("Offre-moi un café", dashboard)

    def test_home_displays_active_filter(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.make_store(temporary)
            store.save_custom_filter(
                Filters(id="custom", name="64 Go RAM", custom=True)
            )
            store.set_active_filter("custom")
            manager = ScanManager(store, client=None, notifier=EmailNotifier({}))

            dashboard = render_dashboard(store, manager, EmailNotifier({}))
            home = dashboard.split('<section class="screen screen-reglages"', 1)[0]

            self.assertIn("Filtre activé", home)
            self.assertIn("perso1 — 64 Go RAM", home)

    def test_archives_use_the_shared_application_header(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.make_store(temporary)

            archives = render_archives(store)

            self.assertIn("Pilotage local", archives)
            self.assertIn("<h1>scanovhweb</h1>", archives)
            self.assertIn("https://ko-fi.com/nokoa77", archives)
            self.assertIn(
                "Disponibilités et prix des serveurs OVHcloud, au même endroit.",
                archives,
            )

    def test_settings_include_preferences_filters_and_second_schedule(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.make_store(temporary)
            store.save_reference(
                ReferenceConfig(
                    server_preferences="CPU rapide et RAM généreuse.",
                    installation_ttc=25.0,
                )
            )
            store.save_scan_schedule(
                ScanSchedule(second_enabled=True, second_minute=32)
            )
            store.save_custom_filter(
                Filters(id="custom", name="Mes serveurs", custom=True)
            )
            manager = ScanManager(store, client=None, notifier=EmailNotifier({}))

            dashboard = render_dashboard(
                store, manager, EmailNotifier({}), active="reglages"
            )

            self.assertIn('name="server_preferences"', dashboard)
            self.assertIn("CPU rapide et RAM généreuse.", dashboard)
            self.assertIn('name="installation_ttc"', dashboard)
            self.assertIn('value="25.0"', dashboard)
            self.assertIn('action="/filters/create"', dashboard)
            self.assertIn('action="/email"', dashboard)
            self.assertIn('name="email_to"', dashboard)
            self.assertIn('name="email_auto"', dashboard)
            self.assertIn('name="email_manual"', dashboard)
            self.assertIn('name="min_cpu_frequency_ghz"', dashboard)
            self.assertIn('name="max_installation_ttc"', dashboard)
            self.assertIn('name="max_recurring_price_ttc"', dashboard)
            self.assertIn('name="max_ram_gb"', dashboard)
            self.assertIn("défaut1", dashboard)
            self.assertIn("défaut2", dashboard)
            self.assertIn("perso1", dashboard)
            self.assertIn('action="/filters/delete"', dashboard)
            self.assertIn('name="second_enabled"', dashboard)
            self.assertIn('name="second_minute"', dashboard)
            self.assertIn("2e passage", dashboard)
            settings = dashboard.split(
                'class="screen screen-reglages active"', 1
            )[1]
            self.assertIn('id="planification"', settings)


if __name__ == "__main__":
    unittest.main()
