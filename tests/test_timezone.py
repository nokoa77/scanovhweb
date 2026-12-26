import os
import unittest
from unittest.mock import patch

from scanovhweb.timezone import get_timezone, now


class TimezoneTests(unittest.TestCase):
    def test_default_is_paris(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(get_timezone().key, "Europe/Paris")
            self.assertEqual(now().tzinfo.key, "Europe/Paris")

    def test_custom_timezone(self):
        with patch.dict(os.environ, {"APP_TIMEZONE": "UTC"}):
            self.assertEqual(get_timezone().key, "UTC")

    def test_invalid_timezone_has_clear_error(self):
        with patch.dict(os.environ, {"APP_TIMEZONE": "Not/A_Zone"}):
            with self.assertRaisesRegex(RuntimeError, "Fuseau horaire inconnu"):
                get_timezone()


if __name__ == "__main__":
    unittest.main()
