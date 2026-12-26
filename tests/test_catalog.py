import unittest

from scanovhweb.catalog import parse_catalog

CARD_HTML = """
<div class="ods-card--all-server" data-product="true" data-product-id="RISE-2-|-Intel-Xeon-E-2388G">
<a href=https://eco.ovhcloud.com/fr/rise/rise-2/>Configurer</a>
<div class="d-none" data-plancode=24rise02-v2>
<span class="price-value">64,99 €</span><span class="price-vat">soit 77,99 € TTC/mois</span>
</div>
<div class="d-none" data-plancode="24rise02-v2-mum">
<span class="price-value">112,99 €</span><span class="price-vat">soit 135,59 € TTC/mois</span>
</div>
<div class="ods-card--all-server__cta"></div>
<span>8 c / 16 t 3,7 GHz / 5 GHz</span>
</div>
<div class="ods-card--all-server" data-product-id="KS-A-|-Intel-i7-6700k">
<a href="https://eco.ovhcloud.com/fr/kimsufi/ks-a/">Configurer</a>
<div class="d-none" data-plancode=24hci-a2>
<span class="price-value">54,99 €</span><span class="price-vat">soit 65,99 € TTC/mois</span>
</div>
<div class="ods-card--all-server__cta"></div>
<span>4 c / 8 t</span>
</div>
"""


class CatalogTests(unittest.TestCase):
    def test_parse_offers_and_plan_prices(self):
        offers = parse_catalog(CARD_HTML)
        self.assertEqual(len(offers), 2)

        rise = offers[0]
        self.assertEqual(rise.name, "RISE-2")
        self.assertEqual(rise.cpu_model, "Intel Xeon E 2388G")
        self.assertEqual(rise.cores, 8)
        self.assertEqual(rise.threads, 16)
        self.assertEqual(rise.cpu_frequency, "3,7-5")
        self.assertEqual(rise.page_url, "https://eco.ovhcloud.com/fr/rise/rise-2/")
        self.assertEqual(rise.plan_prices["24rise02-v2"]["ht"], 64.99)
        self.assertEqual(rise.plan_prices["24rise02-v2"]["ttc"], 77.99)
        self.assertEqual(rise.plan_prices["24rise02-v2-mum"]["ttc"], 135.59)

        ks_a = offers[1]
        self.assertEqual(ks_a.cores, 4)
        self.assertEqual(ks_a.threads, 8)
        self.assertEqual(ks_a.plan_prices["24hci-a2"]["ttc"], 65.99)


if __name__ == "__main__":
    unittest.main()
