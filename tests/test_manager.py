import tempfile
import unittest
from pathlib import Path

from scanovhweb.manager import ScanManager
from scanovhweb.models import OfferVariant
from scanovhweb.notifier import EmailNotifier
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


class RecordingStore(StateStore):
    def __init__(self, path):
        self.progress_messages = []
        super().__init__(path)

    def set_scan_progress(self, message):
        self.progress_messages.append(message)
        super().set_scan_progress(message)


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    def send_new(self, variants):
        self.sent.append(variants)


class FakeLLM:
    enabled = True

    def analyze_variant(self, reference, variant):
        return "Analyse test"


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

    def test_llm_analysis_and_identical_scan(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            client = FakeClient([make_variant("one")])
            notifier = EmailNotifier({})
            manager = ScanManager(store, client, notifier, FakeLLM())

            manager._run()
            self.assertEqual(
                store.report()["variants"][0]["llm_analysis"], "Analyse test"
            )
            self.assertFalse(store.report()["identical"])

            manager._run()
            self.assertTrue(store.report()["identical"])

    def test_llm_progress_counts_offers(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = RecordingStore(Path(temporary) / "state.json")
            first = make_variant("one")
            second = make_variant("two")
            second.ram = "64 Go"
            manager = ScanManager(
                store,
                FakeClient([first, second]),
                EmailNotifier({}),
                FakeLLM(),
            )

            manager._run()

            self.assertTrue(
                any(
                    "Analyse LLM de l'offre 1 sur 2" in message
                    for message in store.progress_messages
                )
            )
            self.assertTrue(
                any(
                    "Analyse LLM de l'offre 2 sur 2" in message
                    for message in store.progress_messages
                )
            )

    def test_scan_reports_five_steps(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = RecordingStore(Path(temporary) / "state.json")
            manager = ScanManager(
                store,
                FakeClient([make_variant("one")]),
                EmailNotifier({}),
            )

            manager._run()

            steps = []
            for message in store.progress_messages:
                if not message.startswith("Étape "):
                    continue
                step = int(message.split()[1])
                if step not in steps:
                    steps.append(step)
            self.assertEqual(steps, [1, 2, 3, 4, 5])
            self.assertTrue(
                any("Étape 1 sur 5" in message for message in store.progress_messages)
            )
            self.assertTrue(
                any("Étape 5 sur 5" in message for message in store.progress_messages)
            )


if __name__ == "__main__":
    unittest.main()
