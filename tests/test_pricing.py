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


def make_installation_pricing(price: int, tax: int = 0) -> dict:
    return {
        "mode": "default",
        "phase": 0,
        "capacities": ["installation"],
        "interval": 0,
        "intervalUnit": "none",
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

    def test_recurring_price_uses_plan_addon_families(self):
        catalog = PricingCatalog(
            {
                "plans": [
                    {
                        "planCode": "24sysgame022",
                        "product": "24sysgame02",
                        "pricings": [make_pricing(6499000000, 1299800000)],
                        "addonFamilies": [
                            {
                                "name": "memory",
                                "addons": [
                                    "ram-64g-ecc-2666-24sysgame02",
                                    "ram-128g-ecc-2666-24sysgame02",
                                ],
                            },
                            {
                                "name": "storage",
                                "addons": ["softraid-2x960nvme-24sysgame"],
                            },
                        ],
                    }
                ],
                "addons": [
                    {
                        "planCode": "ram-64g-ecc-2666-24sysgame02",
                        "product": "ram-64g-ecc-2666",
                        "pricings": [make_pricing(0, 0)],
                    },
                    {
                        "planCode": "ram-128g-ecc-2666-24sysgame02",
                        "product": "ram-128g-ecc-2666",
                        "pricings": [make_pricing(2000000000, 400000000)],
                    },
                    {
                        "planCode": "softraid-2x960nvme-24sysgame",
                        "product": "softraid-2x960nvme",
                        "pricings": [make_pricing(0, 0)],
                    },
                    {
                        "planCode": "ram-128g-ecc-2666-other",
                        "product": "ram-128g-ecc-2666",
                        "pricings": [make_pricing(9900000000, 1980000000)],
                    },
                ],
            }
        )

        self.assertEqual(
            catalog.price_for_fqn(
                "24sysgame022.ram-128g-ecc-2666.softraid-2x960nvme"
            ),
            {"ht": 84.99, "ttc": 101.99},
        )

    def test_installation_price_uses_plan_addon_families(self):
        catalog = PricingCatalog(
            {
                "plans": [
                    {
                        "planCode": "24sysgame022",
                        "pricings": [
                            make_pricing(6499000000, 1299800000),
                            make_installation_pricing(6499000000, 1299800000),
                        ],
                        "addonFamilies": [
                            {
                                "name": "memory",
                                "addons": ["ram-128g-ecc-2666-24sysgame02"],
                            }
                        ],
                    }
                ],
                "addons": [
                    {
                        "planCode": "ram-128g-ecc-2666-24sysgame02",
                        "product": "ram-128g-ecc-2666",
                        "pricings": [
                            make_pricing(2000000000, 400000000),
                            make_installation_pricing(1000000000, 200000000),
                        ],
                    }
                ],
            }
        )
        fqn = "24sysgame022.ram-128g-ecc-2666"

        self.assertEqual(
            catalog.price_for_fqn(fqn), {"ht": 84.99, "ttc": 101.99}
        )
        self.assertEqual(
            catalog.installation_for_fqn(fqn), {"ht": 74.99, "ttc": 89.99}
        )

    def test_unknown_plan_returns_none(self):
        catalog = PricingCatalog({"plans": [], "addons": []})
        self.assertIsNone(catalog.price_for_fqn("unknown.ram-32g"))


if __name__ == "__main__":
    unittest.main()
