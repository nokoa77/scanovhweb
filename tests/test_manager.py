import tempfile
import unittest
from pathlib import Path

from scanovhweb.manager import ScanManager
from scanovhweb.models import OfferVariant
from scanovhweb.storage import StateStore


def make_variant(key: str) -> OfferVariant:
    return OfferVariant(
        key=key,
        server="RISE-2",
        cpu_model="Intel Xeon E 2388G",
        cores=8,
        threads=16,
        ram="32 Go",
        disks="2 × 512 Go NVMe",
        plan_code="24rise02-v2",
        configuration="fqn",
        location="Gravelines",
        availability="1H-low",
        price_ht=64.99,
        price_ttc=77.99,
        page_url="https://eco.ovhcloud.com/fr/rise/rise-2/",
    )


class FakeClient:
    def __init__(self, variants):
        self.variants = variants

    def scan(self, filters, progress=None):
        if progress:
            progress("test")
        return self.variants, []


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    def send_new(self, variants):
        self.sent.append(variants)


class ManagerTests(unittest.TestCase):
    def test_only_new_variants_trigger_email(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            first = make_variant("first")
            second = make_variant("second")
            client = FakeClient([first])
            notifier = FakeNotifier()
            manager = ScanManager(store, client, notifier)

            manager._run()
            self.assertEqual(len(notifier.sent), 1)
            self.assertEqual(notifier.sent[0], [first])

            manager._run()
            self.assertEqual(len(notifier.sent), 1)

            client.variants = [first, second]
            manager._run()
            self.assertEqual(len(notifier.sent), 2)
            self.assertEqual(notifier.sent[1], [second])
            self.assertEqual(len(store.scan_history()), 3)

            manager._run(auto=True)
            self.assertTrue(store.report()["auto"])


if __name__ == "__main__":
    unittest.main()
