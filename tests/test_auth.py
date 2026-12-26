import base64
import unittest

from scanovhweb.web import credentials_valid


class AuthTests(unittest.TestCase):
    def test_valid_credentials(self):
        header = "Basic " + base64.b64encode(b"admin:NASC").decode("ascii")
        self.assertTrue(credentials_valid(header, "admin", "NASC"))

    def test_invalid_credentials(self):
        wrong_password = "Basic " + base64.b64encode(b"admin:wrong").decode("ascii")
        self.assertFalse(credentials_valid(wrong_password, "admin", "NASC"))
        self.assertFalse(credentials_valid("", "admin", "NASC"))
        self.assertFalse(credentials_valid("Basic !!!", "admin", "NASC"))


if __name__ == "__main__":
    unittest.main()
