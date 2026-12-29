import base64
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode

from scanovhweb.llm import LLMClient
from scanovhweb.manager import ScanManager
from scanovhweb.models import Filters
from scanovhweb.notifier import EmailNotifier
from scanovhweb.storage import StateStore
from scanovhweb.web import ScanHTTPServer


class WebAuthTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        store = StateStore(Path(self.temporary.name) / "state.json")
        notifier = EmailNotifier({}, store=store)
        manager = ScanManager(store, client=None, notifier=notifier)
        self.server = ScanHTTPServer(
            ("127.0.0.1", 0),
            store,
            manager,
            notifier,
            LLMClient({}),
            username="admin",
            password="NASC",
        )
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temporary.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        content = response.read()
        result = response.status, dict(response.getheaders()), content
        connection.close()
        return result

    def test_password_form_session_logout_and_basic_api(self):
        status, _, body = self.request("GET", "/login")
        self.assertEqual(status, 200)
        self.assertIn(b'type="password"', body)
        self.assertIn(b'action="/login"', body)
        self.assertIn(b"ko-fi.com/nokoa77", body)

        status, headers, _ = self.request("GET", "/")
        self.assertEqual(status, 302)
        self.assertEqual(headers["Location"], "/login")

        status, _, _ = self.request("GET", "/api/status")
        self.assertEqual(status, 401)

        form_headers = {"Content-Type": "application/x-www-form-urlencoded"}
        status, _, body = self.request(
            "POST", "/login", urlencode({"password": "wrong"}), form_headers
        )
        self.assertEqual(status, 401)
        self.assertIn(b"Mot de passe incorrect", body)

        status, headers, _ = self.request(
            "POST", "/login", urlencode({"password": "NASC"}), form_headers
        )
        self.assertEqual(status, 303)
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])

        status, _, _ = self.request("GET", "/", headers={"Cookie": cookie})
        self.assertEqual(status, 200)

        basic = base64.b64encode(b"admin:NASC").decode("ascii")
        status, _, _ = self.request(
            "GET", "/api/status", headers={"Authorization": f"Basic {basic}"}
        )
        self.assertEqual(status, 200)

        status, headers, _ = self.request("GET", "/logout", headers={"Cookie": cookie})
        self.assertEqual(status, 303)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])

        status, _, _ = self.request("GET", "/", headers={"Cookie": cookie})
        self.assertEqual(status, 302)

    def test_settings_handlers_persist_preferences_schedule_and_filter_deletion(self):
        basic = base64.b64encode(b"admin:NASC").decode("ascii")
        headers = {
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        status, response_headers, _ = self.request(
            "POST",
            "/reference",
            urlencode(
                {
                    "server_preferences": "CPU rapide et RAM généreuse.",
                    "installation_ttc": "25,5",
                }
            ),
            headers,
        )
        self.assertEqual(status, 303)
        self.assertEqual(response_headers["Location"], "/reglages")
        self.assertEqual(
            self.server.store.reference().server_preferences,
            "CPU rapide et RAM généreuse.",
        )
        self.assertEqual(self.server.store.reference().installation_ttc, 25.5)
        self.assertEqual(self.server.store.reference().cores, 6)

        status, response_headers, _ = self.request(
            "POST",
            "/schedule",
            urlencode(
                {
                    "enabled": "on",
                    "start_hour": "9",
                    "end_hour": "18",
                    "interval_hours": "3",
                    "minute": "0",
                    "second_enabled": "on",
                    "second_start_hour": "20",
                    "second_end_hour": "22",
                    "second_interval_hours": "2",
                    "second_minute": "15",
                }
            ),
            headers,
        )
        self.assertEqual(status, 303)
        self.assertEqual(response_headers["Location"], "/reglages#planification")
        schedule = self.server.store.scan_schedule()
        self.assertTrue(schedule.second_enabled)
        self.assertEqual(schedule.second_start_hour, 20)
        self.assertEqual(schedule.second_minute, 15)

        custom_filter = Filters(id="custom", name="Personnel", custom=True)
        self.server.store.save_custom_filter(custom_filter)
        self.server.store.set_active_filter("custom")
        status, _, _ = self.request(
            "POST",
            "/filters/delete",
            urlencode({"filter_id": "custom"}),
            headers,
        )
        self.assertEqual(status, 303)
        self.assertEqual(self.server.store.custom_filters(), [])
        self.assertEqual(self.server.store.active_filter().id, "france_8_16")

    def test_email_settings_persist_and_control_auto_manual_notifications(self):
        basic = base64.b64encode(b"admin:NASC").decode("ascii")
        headers = {
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        status, response_headers, _ = self.request(
            "POST",
            "/email",
            urlencode(
                {
                    "email_enabled": "true",
                    "email_to": "alertes@example.com",
                    "email_auto": "false",
                    "email_manual": "true",
                }
            ),
            headers,
        )

        self.assertEqual(status, 303)
        self.assertEqual(response_headers["Location"], "/reglages")
        settings = self.server.store.email_settings()
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.to_address, "alertes@example.com")
        self.assertFalse(settings.auto_enabled)
        self.assertTrue(settings.manual_enabled)
        self.assertTrue(self.server.notifier.enabled)
        self.assertEqual(self.server.notifier.to_address, "alertes@example.com")
        self.assertFalse(self.server.notifier.allows(auto=True))
        self.assertTrue(self.server.notifier.allows(auto=False))

        self.request(
            "POST",
            "/email",
            urlencode(
                {
                    "email_enabled": "false",
                    "email_to": "alertes@example.com",
                    "email_auto": "true",
                    "email_manual": "false",
                }
            ),
            headers,
        )
        self.assertFalse(self.server.notifier.enabled)
        self.assertFalse(self.server.notifier.allows(auto=True))
        self.assertFalse(self.server.notifier.allows(auto=False))

    def test_planning_route_redirects_to_settings(self):
        basic = base64.b64encode(b"admin:NASC").decode("ascii")
        status, headers, _ = self.request(
            "GET",
            "/planification",
            headers={"Authorization": f"Basic {basic}"},
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/reglages#planification")

    def test_manual_filter_supports_cpu_installation_price_and_ram(self):
        basic = base64.b64encode(b"admin:NASC").decode("ascii")
        headers = {
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        status, response_headers, _ = self.request(
            "POST",
            "/filters/create",
            urlencode(
                {
                    "name": "Serveurs CPU et RAM",
                    "countries": "FR",
                    "min_cpu_frequency_ghz": "4,0",
                    "min_ram_gb": "64",
                    "max_ram_gb": "128",
                    "max_installation_ttc": "100",
                    "max_recurring_price_ttc": "80",
                    "disk_types": "SSD,NVME",
                    "exclude_disk_types": "SATA",
                }
            ),
            headers,
        )

        self.assertEqual(status, 303)
        self.assertEqual(response_headers["Location"], "/reglages")
        active = self.server.store.active_filter()
        self.assertTrue(active.custom)
        self.assertEqual(active.min_cpu_frequency_ghz, 4.0)
        self.assertEqual(active.min_ram_gb, 64.0)
        self.assertEqual(active.max_ram_gb, 128.0)
        self.assertEqual(active.max_installation_ttc, 100.0)
        self.assertEqual(active.max_recurring_price_ttc, 80.0)
        self.assertEqual(active.disk_types, ["SSD", "NVME"])
        self.assertEqual(active.exclude_disk_types, ["SATA"])

    def test_filter_generation_uses_fallback_for_empty_llm_response(self):
        self.server.llm = LLMClient({"LLM_API_KEY": "test"})
        self.server.llm.chat = lambda system, user, **kwargs: ""
        basic = base64.b64encode(b"admin:NASC").decode("ascii")
        headers = {
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        }

        status, response_headers, _ = self.request(
            "POST",
            "/filters/generate",
            urlencode({"description": "France SSD"}),
            headers,
        )

        self.assertEqual(status, 303)
        self.assertEqual(response_headers["Location"], "/reglages")
        filters = self.server.store.custom_filters()
        self.assertEqual(len(filters), 1)
        self.assertEqual(filters[0].name, "France SSD")
        self.assertEqual(filters[0].disk_types, ["SSD"])
        self.assertIsNone(self.server.store.last_error())


if __name__ == "__main__":
    unittest.main()
