import unittest

from scanovhweb.llm import LLMClient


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


if __name__ == "__main__":
    unittest.main()
