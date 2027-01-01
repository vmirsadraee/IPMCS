"""Public sign-in options; standalone isolated test with synthetic settings."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
ORIGIN = "https://options.example.test"
EMAIL = {
    "IPMCS_EMAIL_REGISTRATION_ENABLED": "1",
    "IPMCS_EMAIL_TRANSPORT": "smtp",
    "IPMCS_PUBLIC_ORIGIN": ORIGIN,
    "IPMCS_SMTP_HOST": "smtp.example.test",
    "IPMCS_SMTP_USERNAME": "synthetic-user",
    "IPMCS_SMTP_PASSWORD": "synthetic-smtp-secret",
    "IPMCS_SMTP_FROM": "noreply@example.test",
    "IPMCS_SMTP_MODE": "starttls",
    "IPMCS_SMTP_PORT": "587",
}
GOOGLE = {
    "IPMCS_GOOGLE_LOGIN_ENABLED": "1",
    "IPMCS_PUBLIC_ORIGIN": ORIGIN,
    "IPMCS_GOOGLE_CLIENT_ID": "synthetic-client.apps.googleusercontent.com",
    "IPMCS_GOOGLE_CLIENT_SECRET": "synthetic-google-secret",
}


class AuthOptionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        cls.temp = tempfile.TemporaryDirectory(prefix="ipmcs_options_")
        cls.addClassCleanup(cls.temp.cleanup)
        path = Path(cls.temp.name) / "options.db"
        env = patch.dict(os.environ, {
            "IPMCS_DB_PATH": str(path), "IPMCS_ALLOWED_ORIGINS": ORIGIN,
            "IPMCS_SECURE_COOKIE": "1",
        })
        env.start()
        cls.addClassCleanup(env.stop)
        sys.path.insert(0, str(BACKEND))
        cls.addClassCleanup(sys.path.remove, str(BACKEND))
        from main import app
        from database import engine
        from fastapi.testclient import TestClient
        cls.addClassCleanup(engine.dispose)
        assert Path(engine.url.database).resolve() == path
        cls.client = TestClient(app, base_url=ORIGIN)
        cls.addClassCleanup(cls.client.close)

    def options(self, email, google):
        response = self.client.get("/api/auth/options")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"email_registration": email, "google_signin": google})
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        self.assertNotIn("set-cookie", response.headers)

    def test_disabled_and_independent_options(self):
        with patch.dict(os.environ, {**EMAIL, **GOOGLE,
                        "IPMCS_EMAIL_REGISTRATION_ENABLED": "0", "IPMCS_GOOGLE_LOGIN_ENABLED": "0"}):
            self.options(False, False)
        with patch.dict(os.environ, {**EMAIL, **GOOGLE, "IPMCS_GOOGLE_LOGIN_ENABLED": "0"}):
            self.options(True, False)
        with patch.dict(os.environ, {**EMAIL, **GOOGLE, "IPMCS_EMAIL_REGISTRATION_ENABLED": "0"}):
            self.options(False, True)
        with patch.dict(os.environ, {**EMAIL, **GOOGLE}):
            self.options(True, True)

    def test_missing_configuration_and_insecure_origin_fail_closed(self):
        with patch.dict(os.environ, {**EMAIL, **GOOGLE, "IPMCS_SMTP_PASSWORD": "",
                        "IPMCS_GOOGLE_CLIENT_SECRET": ""}):
            self.options(False, False)
        with patch.dict(os.environ, {**EMAIL, **GOOGLE, "IPMCS_PUBLIC_ORIGIN": "https://wrong.example.test"}):
            self.options(False, False)
        with patch.dict(os.environ, {**EMAIL, **GOOGLE}), \
                patch("registration_routes.SECURE_COOKIE", False), patch("google_routes.SECURE_COOKIE", False):
            self.options(False, False)

    def test_https_option_without_smtp_and_no_secret_disclosure(self):
        settings = {
            **EMAIL,
            "IPMCS_EMAIL_TRANSPORT": "sakoo_https",
            "IPMCS_SAKOO_API_KEY": "sakoo_em_synthetic_options",
            "IPMCS_SAKOO_FROM": "noreply@notify.example.test",
            "IPMCS_SMTP_HOST": "",
            "IPMCS_SMTP_PASSWORD": "",
            "IPMCS_GOOGLE_LOGIN_ENABLED": "0",
        }
        with patch.dict(os.environ, settings):
            self.options(True, False)
            with patch.dict(os.environ, {"IPMCS_SAKOO_API_KEY": ""}):
                self.options(False, False)
            with patch.dict(os.environ, {"IPMCS_EMAIL_TRANSPORT": "unknown"}):
                self.options(False, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
