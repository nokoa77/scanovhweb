import json
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

from scanovhweb.llm import LLMAPIError, LLMClient, PROMPT_CACHE_KEY
from scanovhweb.models import OfferVariant, ReferenceConfig


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def completion_payload(content="ok", usage=None):
    return {
        "choices": [{"message": {"content": content}}],
        "usage": usage
        or {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


class LLMTests(unittest.TestCase):
    def test_disabled_without_api_key(self):
        client = LLMClient({})
        self.assertFalse(client.enabled)
        with self.assertRaises(RuntimeError):
            client.chat("system", "user")

    def test_generate_filter_from_llm_json(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user, **kwargs: (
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
        client.chat = lambda system, user, **kwargs: (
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

        def fake_chat(system, user, **kwargs):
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

    def test_generate_filter_reads_extended_criteria(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        captured = {}

        def fake_chat(system, user, **kwargs):
            captured["system"] = system
            return (
                '{"name":"France CPU et RAM","countries":["FR"],'
                '"min_cpu_frequency_ghz":4,"min_ram_gb":64,"max_ram_gb":128,'
                '"max_installation_ttc":100,"max_recurring_price_ttc":80}'
            )

        client.chat = fake_chat
        filter = client.generate_filter("France CPU et RAM")

        self.assertIn("éliminatoire", captured["system"])
        self.assertEqual(filter.min_cpu_frequency_ghz, 4.0)
        self.assertEqual(filter.min_ram_gb, 64.0)
        self.assertEqual(filter.max_ram_gb, 128.0)
        self.assertEqual(filter.max_installation_ttc, 100.0)
        self.assertEqual(filter.max_recurring_price_ttc, 80.0)

    def test_generate_filter_fallback_reads_extended_criteria(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user, **kwargs: ""

        filter = client.generate_filter(
            "France, RAM ≥ 64 Go, CPU ≥ 4 GHz, "
            "installation ≤ 100 €, loyer récurrent ≤ 80 €"
        )

        self.assertEqual(filter.countries, ["FR"])
        self.assertEqual(filter.min_ram_gb, 64.0)
        self.assertEqual(filter.min_cpu_frequency_ghz, 4.0)
        self.assertEqual(filter.max_installation_ttc, 100.0)
        self.assertEqual(filter.max_recurring_price_ttc, 80.0)

    def test_filter_generation_uses_low_reasoning_and_500_tokens(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        captured = {}

        def fake_chat(system, user, **kwargs):
            captured.update(kwargs)
            return '{"name":"Filtre","countries":["FR"]}'

        client.chat = fake_chat
        client.generate_filter("serveurs en France")

        self.assertEqual(captured["max_tokens"], 500)
        self.assertEqual(captured["reasoning_effort"], "low")

    def test_generate_filter_extracts_json_from_markdown(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user, **kwargs: (
            '```json\n{"name":"France SSD","countries":["FR"],'
            '"disk_types":["SSD"]}\n```'
        )

        filter = client.generate_filter("France SSD")

        self.assertEqual(filter.name, "France SSD")
        self.assertEqual(filter.countries, ["FR"])
        self.assertEqual(filter.disk_types, ["SSD"])

    def test_generate_filter_falls_back_for_empty_llm_response(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user, **kwargs: ""

        with self.assertLogs("scanovhweb.llm", level="WARNING") as logs:
            filter = client.generate_filter("France SSD")

        self.assertEqual(filter.name, "France SSD")
        self.assertEqual(filter.countries, ["FR"])
        self.assertEqual(filter.disk_types, ["SSD"])
        self.assertTrue(any("Invalid LLM filter response" in entry for entry in logs.output))

    def test_generate_filter_invalid_response_keeps_detail_when_fallback_is_unsafe(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        client.chat = lambda system, user, **kwargs: "réponse non JSON"

        with self.assertRaisesRegex(ValueError, "Réponse LLM invalide"):
            client.generate_filter("Filtre sans critère reconnaissable")

    def test_default_model_is_flash_and_model_is_configurable(self):
        self.assertEqual(LLMClient({}).model, "mistral-5-flash")
        self.assertEqual(LLMClient({"LLM_MODEL": "custom"}).model, "custom")
        self.assertEqual(LLMClient({"MISTRAL_MODEL": "legacy"}).model, "legacy")

    def test_analysis_prompt_contains_server_preferences(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        captured = {}

        def fake_chat(system, user, **kwargs):
            captured["user"] = user
            captured["options"] = kwargs
            return "analyse"

        client.chat = fake_chat
        reference = ReferenceConfig(
            price_ttc=100.0,
            installation_ttc=20.0,
            server_preferences=(
                "Je veux un CPU rapide, 64 Go de RAM, des frais d’installation limités "
                "et un loyer proche de la référence."
            ),
        )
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

        self.assertIn("Je veux un CPU rapide", captured["user"])
        self.assertIn("non éliminatoire", captured["user"])
        self.assertIn("Loyer récurrent", captured["user"])
        self.assertIn("Installation", captured["user"])
        self.assertIn("ne filtrent pas", captured["user"])
        self.assertEqual(captured["options"]["max_tokens"], 300)
        self.assertEqual(captured["options"]["reasoning_effort"], "low")
        self.assertEqual(captured["options"]["prompt_cache_key"], PROMPT_CACHE_KEY)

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
    def test_reasoning_400_retries_without_parameter(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        requests = []
        error = HTTPError(
            "https://api.mistral.ai/v1/chat/completions",
            400,
            "Bad Request",
            {},
            BytesIO(b'{"message":"Invalid reasoning_effort"}'),
        )

        def fake_urlopen(request, timeout):
            requests.append(request)
            if len(requests) == 1:
                raise error
            return FakeResponse(completion_payload())

        with patch("scanovhweb.llm.urlopen", side_effect=fake_urlopen):
            content = client.chat("system", "user", reasoning_effort="low")

        self.assertEqual(content, "ok")
        self.assertEqual(len(requests), 2)
        first_payload = json.loads(requests[0].data)
        second_payload = json.loads(requests[1].data)
        self.assertEqual(first_payload["reasoning_effort"], "low")
        self.assertNotIn("reasoning_effort", second_payload)

    def test_batch_reasoning_400_retries_without_parameter(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        uploads = []
        job_requests = []

        def fake_upload(content):
            uploads.append(content)
            return f"file-{len(uploads)}"

        def fake_request_json(method, path, payload=None):
            job_requests.append(payload)
            if len(job_requests) == 1:
                raise LLMAPIError(400, "Invalid reasoning_effort")
            return {"id": "job-1", "status": "QUEUED"}

        client._upload_batch_file = fake_upload
        client._request_json = fake_request_json
        client.create_batch([("variant-1", "system", "user")])

        self.assertEqual(len(uploads), 2)
        first_body = json.loads(uploads[0])["body"]
        second_body = json.loads(uploads[1])["body"]
        self.assertEqual(first_body["reasoning_effort"], "low")
        self.assertNotIn("reasoning_effort", second_body)
        self.assertEqual(len(job_requests), 2)

    def test_batch_jsonl_and_result_usage(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        variant = SimpleNamespace(
            key="variant-1",
            server="SYS-3",
            cores=8,
            threads=16,
            ram="32 Go",
            disks="2 × 512 Go NVMe",
            cpu_model="Intel Xeon",
            cpu_frequency="3,7-5",
            price_ttc=120.0,
        )
        uploaded = {}
        def fake_upload(content):
            uploaded["content"] = content
            return "file-1"

        client._upload_batch_file = fake_upload
        captured = {}

        def fake_request_json(method, path, payload=None):
            captured["method"] = method
            captured["path"] = path
            captured["payload"] = payload
            return {"id": "job-1", "status": "SUCCESS", "output_file": "out-1"}

        client._request_json = fake_request_json
        job = client.create_variant_batch(ReferenceConfig(price_ttc=100.0), [variant])

        line = json.loads(uploaded["content"].decode("utf-8").strip())
        self.assertEqual(line["custom_id"], "variant-1")
        self.assertEqual(line["body"]["model"], "mistral-5-flash")
        self.assertEqual(line["body"]["max_tokens"], 300)
        self.assertNotIn("temperature", line["body"])
        self.assertEqual(line["body"]["reasoning_effort"], "low")
        self.assertEqual(line["body"]["prompt_cache_key"], PROMPT_CACHE_KEY)
        self.assertEqual(captured["path"], "/batch/jobs")
        self.assertEqual(captured["payload"]["endpoint"], "/v1/chat/completions")

        result = {
            "custom_id": "variant-1",
            "response": {
                "status_code": 200,
                "body": {
                    "choices": [{"message": {"content": "analyse batch"}}],
                    "usage": {
                        "prompt_tokens": 20,
                        "completion_tokens": 7,
                        "total_tokens": 27,
                        "prompt_tokens_details": {"cached_tokens": 10},
                    },
                },
            },
        }
        client._request_bytes = lambda method, path: json.dumps(result).encode("utf-8")
        analyses, warnings = client.download_batch_results(job)

        self.assertEqual(analyses, {"variant-1": "analyse batch"})
        self.assertEqual(warnings, [])
        usage = client.usage_summary()
        self.assertEqual(usage["calls"], 1)
        self.assertEqual(usage["total_tokens"], 27)
        self.assertEqual(usage["cached_tokens"], 10)

    def test_openai_compatible_provider_omits_mistral_parameters(self):
        client = LLMClient(
            {
                "LLM_PROVIDER": "openai-compatible",
                "LLM_BASE_URL": "http://127.0.0.1:8000/v1",
                "LLM_MODEL": "local-model",
            }
        )
        self.assertTrue(client.enabled)
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return FakeResponse(completion_payload())

        with patch("scanovhweb.llm.urlopen", side_effect=fake_urlopen):
            result = client.chat(
                "system",
                "user",
                reasoning_effort="low",
                prompt_cache_key=PROMPT_CACHE_KEY,
            )

        self.assertEqual(result, "ok")
        payload = json.loads(captured["request"].data)
        self.assertEqual(payload["model"], "local-model")
        self.assertEqual(payload["temperature"], 0.2)
        self.assertNotIn("reasoning_effort", payload)
        self.assertNotIn("prompt_cache_key", payload)
        self.assertNotIn("Authorization", captured["request"].headers)

    def test_mistral_reasoning_omits_temperature(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            return FakeResponse(completion_payload())

        with patch("scanovhweb.llm.urlopen", side_effect=fake_urlopen):
            client.chat("system", "user", reasoning_effort="low")

        payload = json.loads(captured["request"].data)
        self.assertEqual(payload["reasoning_effort"], "low")
        self.assertNotIn("temperature", payload)

    def test_temperature_reasoning_error_retries_without_temperature(self):
        client = LLMClient({"LLM_API_KEY": "test"})
        requests = []
        error = HTTPError(
            "https://api.mistral.ai/v1/chat/completions",
            400,
            "Bad Request",
            {},
            BytesIO(
                b'{"message":"temperature is controlled by reasoning_effort for this model; omit it or use 1.0."}'
            ),
        )

        def fake_urlopen(request, timeout):
            requests.append(request)
            if len(requests) == 1:
                raise error
            return FakeResponse(completion_payload())

        payload = {
            "model": client.model,
            "messages": [{"role": "user", "content": "user"}],
            "temperature": 0.2,
            "reasoning_effort": "low",
        }
        with patch("scanovhweb.llm.urlopen", side_effect=fake_urlopen):
            result = client._chat_request(payload)

        self.assertEqual(result["choices"][0]["message"]["content"], "ok")
        self.assertEqual(len(requests), 2)
        retry_payload = json.loads(requests[1].data)
        self.assertNotIn("temperature", retry_payload)
        self.assertEqual(retry_payload["reasoning_effort"], "low")

    def test_generic_provider_does_not_use_batch_api(self):
        client = LLMClient(
            {
                "LLM_PROVIDER": "local",
                "LLM_BASE_URL": "http://127.0.0.1:8000/v1",
                "LLM_MODEL": "local-model",
            }
        )
        with self.assertRaisesRegex(RuntimeError, "Batch"):
            client.create_batch([("variant", "system", "user")])


if __name__ == "__main__":
    unittest.main()
