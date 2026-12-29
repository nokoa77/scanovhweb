import tempfile
import unittest
from pathlib import Path

from scanovhweb.manager import ScanManager
from scanovhweb.models import OfferVariant, ReferenceConfig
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

    def allows(self, auto=False):
        return self.enabled

    def __init__(self):
        self.sent = []
        self.auto_flags = []

    def send_new(self, variants, auto=False):
        self.sent.append(variants)
        self.auto_flags.append(auto)


class FakeLLM:
    enabled = True

    def analyze_variant(self, reference, variant):
        return "Analyse test"


class RecordingLLM(FakeLLM):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.batch_calls = []
        self.batch_variants = []
        self.batch_poll_interval = 0

    def analyze_variant(self, reference, variant):
        self.calls.append(variant.key)
        return f"analyse {variant.key}"

    def create_variant_batch(self, reference, variants):
        self.batch_variants = list(variants)
        self.batch_calls.append([variant.key for variant in variants])
        return {"id": "job-1", "status": "QUEUED", "output_file": "output"}

    def get_batch_job(self, job_id):
        return {"id": job_id, "status": "SUCCESS", "output_file": "output"}

    def download_batch_results(self, job):
        return {
            variant.key: f"batch {variant.key}" for variant in self.batch_variants
        }, []

    def usage_summary(self):
        calls = len(self.calls) + len(self.batch_variants)
        return {
            "calls": calls,
            "prompt_tokens": calls * 100,
            "completion_tokens": calls * 20,
            "total_tokens": calls * 120,
            "cached_tokens": 0,
        }


def priced_variant(key: str, price: float) -> OfferVariant:
    variant = make_variant(key)
    variant.price_ht = round(price / 1.2, 2)
    variant.price_ttc = price
    variant.installation_ht = 0.0
    variant.installation_ttc = 0.0
    return variant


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

    def test_notifications_receive_the_scan_type(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            first = make_variant("first")
            second = make_variant("second")
            client = FakeClient([first])
            notifier = FakeNotifier()
            manager = ScanManager(store, client, notifier)

            manager._run()
            client.variants = [first, second]
            manager._run(auto=True)

            self.assertEqual(notifier.auto_flags, [False, True])

    def test_llm_analysis_and_identical_scan(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_reference(ReferenceConfig(price_ttc=100.0))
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
            store.save_reference(ReferenceConfig(price_ttc=100.0))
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
    def test_preferences_analysis_and_iso_reuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_reference(ReferenceConfig(price_ttc=100.0))
            unchanged = priced_variant("same", 120.0)
            previous = unchanged.to_dict()
            previous["llm_analysis"] = "analyse précédente"
            store.save_scan(
                {
                    "scanned_at": "old",
                    "variants": [previous],
                    "warnings": [],
                    "new_keys": [],
                },
                {"same"},
            )
            expensive = priced_variant("expensive", 200.0)
            interesting = priced_variant("interesting", 120.0)
            llm = RecordingLLM()
            manager = ScanManager(
                store,
                FakeClient([unchanged, expensive, interesting]),
                EmailNotifier({}),
                llm,
            )

            manager._run()

            analyses = {
                variant["key"]: variant["llm_analysis"]
                for variant in store.report()["variants"]
            }
            self.assertEqual(analyses["same"], "analyse précédente")
            self.assertEqual(analyses["expensive"], "analyse expensive")
            self.assertEqual(analyses["interesting"], "analyse interesting")
            self.assertEqual(llm.calls, ["expensive", "interesting"])
            self.assertEqual(llm.batch_calls, [])

    def test_auto_scan_uses_batch_for_all_priced_variants(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_reference(ReferenceConfig(price_ttc=100.0))
            interesting = priced_variant("batch", 120.0)
            expensive = priced_variant("over", 200.0)
            llm = RecordingLLM()
            manager = ScanManager(
                store,
                FakeClient([interesting, expensive]),
                EmailNotifier({}),
                llm,
            )

            with self.assertLogs("scanovhweb.manager", level="INFO") as logs:
                manager._run(auto=True)

            self.assertEqual(llm.batch_calls, [["batch", "over"]])
            self.assertEqual(llm.calls, [])
            analyses = {
                variant["key"]: variant["llm_analysis"]
                for variant in store.report()["variants"]
            }
            self.assertEqual(analyses["batch"], "batch batch")
            self.assertEqual(analyses["over"], "batch over")
            self.assertTrue(store.report()["auto"])
            self.assertTrue(
                any(
                    "LLM scan usage" in entry
                    and "calls=2" in entry
                    and "total_tokens=240" in entry
                    for entry in logs.output
                )
            )

    def test_auto_scan_uses_sync_for_non_batch_provider(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_reference(ReferenceConfig(price_ttc=100.0))
            interesting = priced_variant("interesting", 120.0)
            llm = RecordingLLM()
            llm.supports_batch = False
            manager = ScanManager(
                store,
                FakeClient([interesting]),
                EmailNotifier({}),
                llm,
            )

            manager._run(auto=True)

            self.assertEqual(llm.calls, ["interesting"])
            self.assertEqual(llm.batch_calls, [])
            self.assertEqual(
                store.report()["variants"][0]["llm_analysis"],
                "analyse interesting",
            )

    def test_unknown_price_is_analyzed_for_server_preferences(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = StateStore(Path(temporary) / "state.json")
            store.save_reference(ReferenceConfig(price_ttc=100.0))
            variant = priced_variant("unknown", 120.0)
            variant.price_ttc = None
            llm = RecordingLLM()
            manager = ScanManager(
                store, FakeClient([variant]), EmailNotifier({}), llm
            )

            manager._run()

            self.assertEqual(llm.calls, ["unknown"])
            analysis = store.report()["variants"][0]["llm_analysis"]
            self.assertEqual(analysis, "analyse unknown")

    def test_analysis_signature_includes_model(self):
        reference = ReferenceConfig(price_ttc=100.0)
        variant = priced_variant("key", 120.0)
        self.assertNotEqual(
            ScanManager._analysis_signature(reference, variant, "model-a"),
            ScanManager._analysis_signature(reference, variant, "model-b"),
        )

    def test_cpu_change_breaks_iso_signature(self):
        previous = make_variant("key").to_dict()
        previous["cpu_frequency"] = "3,0-4,0"
        current = make_variant("key")
        current.cpu_frequency = "4,0-5,0"
        self.assertFalse(
            ScanManager._is_identical({"variants": [previous]}, [current])
        )

    def test_analysis_signature_includes_server_preferences(self):
        variant = priced_variant("key", 120.0)
        first = ReferenceConfig(
            price_ttc=100.0, server_preferences="Je privilégie un CPU rapide."
        )
        second = ReferenceConfig(
            price_ttc=100.0, server_preferences="Je privilégie beaucoup de RAM."
        )
        self.assertNotEqual(
            ScanManager._analysis_signature(first, variant),
            ScanManager._analysis_signature(second, variant),
        )


if __name__ == "__main__":
    unittest.main()
