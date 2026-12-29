import json
import unittest
from types import SimpleNamespace

from scanovhweb.models import Filters, variant_price_sort_key
from scanovhweb.ovh import OVHClient, is_orderable, parse_configuration

CATALOG_URL = "https://eco.ovhcloud.com/fr/"
API_BASE_URL = "https://www.ovh.com/engine/api/"
FQN = "24rise02-v2.ram-32g-ecc-3200.softraid-2x512nvme"
CATALOG_HTML = """
<div class="ods-card--all-server" data-product-id="RISE-2-|-Intel-Xeon-E-2388G">
<a href=https://eco.ovhcloud.com/fr/rise/rise-2/>Configurer</a>
<div class="d-none" data-plancode=24rise02-v2>
<span class="price-value">64,99 €</span><span class="price-vat">soit 77,99 € TTC/mois</span>
</div>
<div class="ods-card--all-server__cta"></div>
<span>8 c / 16 t</span>
</div>
"""


class OVHTests(unittest.TestCase):
    def test_parse_configuration_variants(self):
        ram, disks = parse_configuration(FQN)
        self.assertEqual(ram, "32 Go")
        self.assertEqual(disks, "2 × 512 Go NVMe")

        ram, disks = parse_configuration(
            "24rise02-v2.ram-128g-ecc-2933.hybridsoftraid-2x6000sa-2x512nvme"
        )
        self.assertEqual(ram, "128 Go")
        self.assertEqual(disks, "2 × 6 To SATA, 2 × 512 Go NVMe")

        ram, disks = parse_configuration(
            "24rise02-v2.ram-32g-ecc-3200.softraid-1x480ssd"
        )
        self.assertEqual(disks, "1 × 480 Go SSD")

    def test_orderable_statuses(self):
        self.assertTrue(is_orderable("available"))
        self.assertTrue(is_orderable("1H-low"))
        self.assertTrue(is_orderable("72H"))
        self.assertFalse(is_orderable("out-of-stock-preorder-allowed"))
        self.assertFalse(is_orderable("unavailable"))

    def test_scan_returns_verified_variants(self):
        def fetcher(url: str) -> bytes:
            if "order/catalog/public/eco" in url:
                def pricing(price: int, tax: int) -> dict:
                    return {
                        "mode": "default",
                        "phase": 1,
                        "capacities": ["renew"],
                        "interval": 1,
                        "intervalUnit": "month",
                        "price": price,
                        "tax": tax,
                    }

                def installation(price: int, tax: int) -> dict:
                    return {
                        "mode": "default",
                        "phase": 0,
                        "capacities": ["installation"],
                        "interval": 0,
                        "intervalUnit": "none",
                        "price": price,
                        "tax": tax,
                    }

                return json.dumps(
                    {
                        "plans": [
                            {
                                "planCode": "24rise02-v2",
                                "pricings": [
                                    pricing(6499000000, 1299800000),
                                    installation(6499000000, 1299800000),
                                ],
                            }
                        ],
                        "addons": [
                            {
                                "planCode": "ram-32g-ecc-3200-24rise02-v2",
                                "pricings": [pricing(0, 0), installation(0, 0)],
                            },
                            {
                                "planCode": "softraid-2x512nvme-24rise02-v2",
                                "pricings": [
                                    pricing(1000000000, 200000000),
                                    installation(1000000000, 200000000),
                                ],
                            },
                        ],
                    }
                ).encode("utf-8")
            if url == CATALOG_URL:
                return CATALOG_HTML.encode("utf-8")
            if "datacenter/availabilities" in url:
                return json.dumps(
                    [
                        {
                            "fqn": FQN,
                            "planCode": "24rise02-v2",
                            "datacenters": [
                                {"availability": "available", "datacenter": "gra"},
                                {"availability": "out-of-stock", "datacenter": "rbx"},
                            ],
                        }
                    ]
                ).encode("utf-8")
            if "/fqn/" in url and "datacenter/gra" in url:
                return json.dumps(
                    [{"availability": "1H-low", "quantity": 1}]
                ).encode("utf-8")
            raise AssertionError(url)

        client = OVHClient(
            catalog_url=CATALOG_URL,
            api_base_url=API_BASE_URL,
            fetcher=fetcher,
        )
        messages = []
        variants, warnings = client.scan(
            Filters(), progress=messages.append
        )

        self.assertTrue(any("RISE-2" in message for message in messages))

        self.assertEqual(warnings, [])
        self.assertEqual(len(variants), 1)
        variant = variants[0]
        self.assertEqual(variant.server, "RISE-2")
        self.assertEqual(variant.ram, "32 Go")
        self.assertEqual(variant.disks, "2 × 512 Go NVMe")
        self.assertEqual(variant.location, "Gravelines")
        self.assertEqual(variant.price_ht, 74.99)
        self.assertEqual(variant.price_ttc, 89.99)
        self.assertEqual(variant.installation_ht, 74.99)
        self.assertEqual(variant.installation_ttc, 89.99)
        self.assertEqual(variant.availability, "1H-low")

        matching, _ = client.scan(
            Filters(
                cores=None,
                threads=None,
                min_ram_gb=32,
                max_recurring_price_ttc=90,
                max_installation_ttc=90,
            )
        )
        self.assertEqual(len(matching), 1)
        too_expensive, _ = client.scan(
            Filters(cores=None, threads=None, max_recurring_price_ttc=80)
        )
        self.assertEqual(too_expensive, [])
        too_much_installation, _ = client.scan(
            Filters(cores=None, threads=None, max_installation_ttc=80)
        )
        self.assertEqual(too_much_installation, [])

        expensive_only, _ = client.scan(
            Filters(cores=None, threads=None, max_price_ttc=60)
        )
        self.assertEqual(expensive_only, [])

    def test_variants_are_sorted_by_recurring_price(self):
        variants = [
            {"server": "cher", "price_ttc": 100.0},
            {"server": "pas-de-prix", "price_ttc": None},
            {"server": "peu-cher", "price_ttc": 20.0},
        ]

        ordered = sorted(variants, key=variant_price_sort_key)

        self.assertEqual(
            [variant["server"] for variant in ordered],
            ["peu-cher", "cher", "pas-de-prix"],
        )

    def test_under_60_filter_uses_total_variant_price(self):
        offer = SimpleNamespace(cores=4, threads=8)
        filters = Filters(cores=None, threads=None, max_price_ttc=60)

        self.assertTrue(
            OVHClient._variant_matches_filters(
                offer, {"ht": 40.0, "ttc": 48.0}, filters
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer, {"ht": 60.0, "ttc": 72.0}, filters
            )
        )

    def test_extended_filters_use_variant_cpu_installation_price_and_ram(self):
        offer = SimpleNamespace(
            cores=8, threads=16, cpu_frequency="3,2-4,6"
        )

        def filters(**changes):
            values = {
                "cores": None,
                "threads": None,
                "min_cpu_frequency_ghz": 4.0,
                "min_ram_gb": 64.0,
                "max_ram_gb": 128.0,
                "max_installation_ttc": 100.0,
                "max_recurring_price_ttc": 90.0,
            }
            values.update(changes)
            return Filters(**values)

        self.assertTrue(
            OVHClient._variant_matches_filters(
                offer,
                {"ttc": 80.0},
                filters(),
                ram_gb=64,
                installation_ttc=50.0,
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer,
                {"ttc": 91.0},
                filters(),
                ram_gb=64,
                installation_ttc=50.0,
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer,
                {"ttc": 80.0},
                filters(),
                ram_gb=64,
                installation_ttc=101.0,
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer,
                {"ttc": 80.0},
                filters(),
                ram_gb=32,
                installation_ttc=50.0,
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer,
                {"ttc": 80.0},
                filters(min_ram_gb=None, max_ram_gb=32),
                ram_gb=64,
                installation_ttc=50.0,
            )
        )
        slow_offer = SimpleNamespace(
            cores=8, threads=16, cpu_frequency="2,0-3,0"
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                slow_offer,
                {"ttc": 80.0},
                filters(),
                ram_gb=64,
                installation_ttc=50.0,
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer,
                {"ttc": None},
                filters(),
                ram_gb=64,
                installation_ttc=50.0,
            )
        )

    def test_disk_filter_is_applied_to_variants(self):
        offer = SimpleNamespace(cores=8, threads=16)
        filters = Filters(
            cores=8,
            threads=16,
            disk_types=["SSD", "NVME"],
            exclude_disk_types=["SATA"],
        )
        prices = {"ttc": 100.0}

        self.assertTrue(
            OVHClient._variant_matches_filters(
                offer, prices, filters, ram_gb=32, disk_types={"NVME"}
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer, prices, filters, ram_gb=32, disk_types={"SATA"}
            )
        )
        self.assertFalse(
            OVHClient._variant_matches_filters(
                offer, prices, filters, ram_gb=32, disk_types={"SATA", "NVME"}
            )
        )

    def test_country_filter(self):
        def fetcher(url: str) -> bytes:
            if "order/catalog/public/eco" in url:
                return b'{"plans": [], "addons": []}'
            if url == CATALOG_URL:
                return CATALOG_HTML.encode("utf-8")
            if "datacenter/availabilities" in url:
                return json.dumps(
                    [
                        {
                            "fqn": FQN,
                            "planCode": "24rise02-v2",
                            "datacenters": [
                                {"availability": "available", "datacenter": "gra"},
                                {"availability": "available", "datacenter": "fra"},
                            ],
                        }
                    ]
                ).encode("utf-8")
            if "/fqn/" in url:
                return json.dumps(
                    [{"availability": "available", "quantity": 1}]
                ).encode("utf-8")
            raise AssertionError(url)

        client = OVHClient(
            catalog_url=CATALOG_URL,
            api_base_url=API_BASE_URL,
            fetcher=fetcher,
        )
        france, _ = client.scan(Filters())
        self.assertEqual([variant.location for variant in france], ["Gravelines"])

        germany, _ = client.scan(Filters(countries=["DE"]))
        self.assertEqual([variant.location for variant in germany], ["Frankfurt"])


if __name__ == "__main__":
    unittest.main()
