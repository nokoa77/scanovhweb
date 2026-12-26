import unittest
from unittest.mock import patch

from scanovhweb.models import OfferVariant
from scanovhweb.notifier import EmailNotifier


def make_variant() -> OfferVariant:
    return OfferVariant(
        key="key",
        server="RISE-2",
        cpu_model="Intel Xeon E 2388G",
        cores=8,
        threads=16,
        ram="32 Go",
        disks="2 × 512 Go NVMe",
        plan_code="24rise02-v2",
        configuration="fqn",
        location="Roubaix",
        availability="available",
        price_ht=64.99,
        price_ttc=77.99,
        page_url="https://eco.ovhcloud.com/fr/rise/rise-2/",
    )


class FakeSMTP:
    def __init__(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.starttls_called = False
        self.login_called = False
        self.sent = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self):
        self.starttls_called = True

    def login(self, user, password):
        self.login_called = True

    def send_message(self, message):
        self.sent = True


class NotifierTests(unittest.TestCase):
    def test_starttls(self):
        fake = FakeSMTP("smtp", 587, 30)
        notifier = EmailNotifier(
            {
                "EMAIL_ENABLED": "true",
                "SMTP_HOST": "smtp",
                "SMTP_TO": "to",
                "SMTP_USE_TLS": "true",
                "SMTP_USE_SSL": "false",
            }
        )
        with patch("scanovhweb.notifier.smtplib.SMTP", return_value=fake) as smtp_cls, patch(
            "scanovhweb.notifier.smtplib.SMTP_SSL"
        ) as ssl_cls:
            notifier.send_new([make_variant()])

        smtp_cls.assert_called_once_with("smtp", 587, timeout=30)
        ssl_cls.assert_not_called()
        self.assertTrue(fake.starttls_called)
        self.assertTrue(fake.sent)

    def test_ssl(self):
        fake = FakeSMTP("smtp", 465, 30)
        notifier = EmailNotifier(
            {
                "EMAIL_ENABLED": "true",
                "SMTP_HOST": "smtp",
                "SMTP_PORT": "465",
                "SMTP_TO": "to",
                "SMTP_USE_TLS": "true",
                "SMTP_USE_SSL": "true",
            }
        )
        with patch("scanovhweb.notifier.smtplib.SMTP_SSL", return_value=fake) as ssl_cls, patch(
            "scanovhweb.notifier.smtplib.SMTP"
        ) as smtp_cls:
            notifier.send_new([make_variant()])

        ssl_cls.assert_called_once_with("smtp", 465, timeout=30)
        smtp_cls.assert_not_called()
        self.assertFalse(fake.starttls_called)
        self.assertTrue(fake.sent)

    def test_error_includes_host_and_port(self):
        class FailingSMTP(FakeSMTP):
            def __enter__(self):
                raise OSError("timed out")

        notifier = EmailNotifier(
            {
                "EMAIL_ENABLED": "true",
                "SMTP_HOST": "smtp",
                "SMTP_TO": "to",
            }
        )
        with patch(
            "scanovhweb.notifier.smtplib.SMTP",
            return_value=FailingSMTP("smtp", 587, 30),
        ):
            with self.assertRaises(RuntimeError) as context:
                notifier.send_new([make_variant()])

        self.assertIn("smtp:587", str(context.exception))


if __name__ == "__main__":
    unittest.main()
