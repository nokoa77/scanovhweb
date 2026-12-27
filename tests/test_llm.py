import json
import unittest
from unittest.mock import patch

from scanovhweb.llm import LLMClient
from scanovhweb.models import OfferVariant, ReferenceConfig


class LLMTests(unittest.TestCase):
    def test_disabled_without_api_key(self):
        client = LLMClient({})
        self.assertFalse(client.enabled)
        with self.assertRaises(RuntimeError):
            client.chat("system", "user")

    def test_generate_filter_from_llm_json(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user: (
            '{"name":"Serveurs en Allemagne","countries":["DE"],'
            '"cores":null,"threads":null,"max_price_ttc":null,"min_ram_gb":null}'
        )

        filter = client.generate_filter("sélectionne les serveurs en Allemagne")

        self.assertEqual(filter.name, "Serveurs en Allemagne")
        self.assertEqual(filter.countries, ["DE"])
        self.assertIsNone(filter.cores)
        self.assertIsNone(filter.threads)
        self.assertTrue(filter.custom)


    def test_generate_filter_uses_description_disk_fallback(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user: (
            '{"name":"France 8c/16t","countries":["FR"],'
            '"cores":8,"threads":16}'
        )

        filter = client.generate_filter(
            "les serveurs 8c/16t en France avec des disques SSD ou NVME (mais pas SATA)"
        )

        self.assertEqual(filter.disk_types, ["SSD", "NVME"])
        self.assertEqual(filter.exclude_disk_types, ["SATA"])
        self.assertIn("SSD/NVMe", filter.name)
        self.assertIn("hors SATA", filter.name)

    def test_generate_filter_reads_disk_fields(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        captured = {}

        def fake_chat(system, user):
            captured["system"] = system
            return (
                '{"name":"France sans SATA","countries":["FR"],'
                '"disk_types":["SSD","NVMe"],"exclude_disk_types":["SATA"]}'
            )

        client.chat = fake_chat
        filter = client.generate_filter("serveurs en France")

        self.assertIn("disk_types", captured["system"])
        self.assertIn("exclude_disk_types", captured["system"])
        self.assertEqual(filter.disk_types, ["SSD", "NVME"])
        self.assertEqual(filter.exclude_disk_types, ["SATA"])
        self.assertIn("hors SATA", filter.name)

    def test_default_model_is_large(self):
        self.assertEqual(LLMClient({}).model, "mistral-large-latest")

    def test_analysis_prompt_contains_budget_thresholds(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        captured = {}

        def fake_chat(system, user):
            captured["user"] = user
            return "analyse"

        client.chat = fake_chat
        reference = ReferenceConfig(price_ttc=100.0)
        variant = OfferVariant(
            key="key",
            server="SYS-3",
            cpu_model="Intel Xeon E 2288G",
            cores=8,
            threads=16,
            ram="32 Go",
            disks="2 × 512 Go NVMe",
            plan_code="24sys03-v3",
            configuration="fqn",
            location="Roubaix",
            availability="available",
            price_ht=125.0,
            price_ttc=150.0,
            page_url="https://eco.ovhcloud.com/fr/soyoustart/sys-3/",
            cpu_frequency="3,7-5",
        )

        client.analyze_variant(reference, variant)

        self.assertIn("+30 %", captured["user"])
        self.assertIn("+50 %", captured["user"])
        self.assertIn("au-delà de +75 %", captured["user"])

    def test_chat_handles_list_content(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(self.payload).encode("utf-8")

        client = LLMClient({"LLM_API_KEY": "test"})
        payload = {
            "choices": [
                {
                    "message": {
                        "content": [
                            {"type": "text", "text": "Bonjour "},
                            {"type": "text", "text": "le monde"},
                        ]
                    }
                }
            ]
        }
        with patch("scanovhweb.llm.urlopen", return_value=FakeResponse(payload)):
            self.assertEqual(client.chat("system", "user"), "Bonjour le monde")


if __name__ == "__main__":
    unittest.main()
