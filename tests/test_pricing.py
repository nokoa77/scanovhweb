import unittest

from scanovhweb.pricing import PricingCatalog


def make_pricing(price: int, tax: int = 0) -> dict:
    return {
        "mode": "default",
        "phase": 1,
        "capacities": ["renew"],
        "interval": 1,
        "intervalUnit": "month",
        "price": price,
        "tax": tax,
    }


class PricingTests(unittest.TestCase):
    def test_recurring_price_includes_addons(self):
        catalog = PricingCatalog(
            {
                "plans": [
                    {
                        "planCode": "24sys03-v3",
                        "pricings": [make_pricing(4199000000, 839800000)],
                    }
                ],
                "addons": [
                    {
                        "planCode": "ram-32g-ecc-2666-24sys03-v3",
                        "pricings": [make_pricing(0, 0)],
                    },
                    {
                        "planCode": "softraid-3x1920nvme-24sys03-v3",
                        "pricings": [make_pricing(6000000000, 1200000000)],
                    },
                ],
            }
        )

        self.assertEqual(
            catalog.price_for_fqn(
                "24sys03-v3.ram-32g-ecc-2666.softraid-3x1920nvme"
            ),
            {"ht": 101.99, "ttc": 122.39},
        )
        self.assertEqual(
            catalog.price_for_fqn(
                "24sys03-v3.ram-32g-ecc-2666.softraid-2x960nvme"
            ),
            {"ht": 41.99, "ttc": 50.39},
        )

    def test_unknown_plan_returns_none(self):
        catalog = PricingCatalog({"plans": [], "addons": []})
        self.assertIsNone(catalog.price_for_fqn("unknown.ram-32g"))


if __name__ == "__main__":
    unittest.main()
