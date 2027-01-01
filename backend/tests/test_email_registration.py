"""Standalone registration tests with intercepted synthetic email; never sends mail."""
import hashlib
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "synthetic-registration-secret"
ORIGIN = "https://registration.example.test"
MAIL_ENV = {
    "IPMCS_EMAIL_REGISTRATION_ENABLED": "1",
    "IPMCS_EMAIL_TRANSPORT": "smtp",
    "IPMCS_SMTP_HOST": "smtp.example.test",
    "IPMCS_SMTP_USERNAME": "synthetic-user",
    "IPMCS_SMTP_PASSWORD": "synthetic-smtp-secret",
    "IPMCS_SMTP_FROM": "noreply@example.test",
    "IPMCS_SMTP_MODE": "starttls",
    "IPMCS_SMTP_PORT": "587",
    "IPMCS_PUBLIC_ORIGIN": ORIGIN,
}


class RegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        cls.temp = tempfile.TemporaryDirectory(prefix="ipmcs_registration_")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.database = cls.folder / "registration.db"
        cls.addClassCleanup(patch.stopall)
        patch.dict(os.environ, {"IPMCS_DB_PATH": str(cls.database),
                               "IPMCS_SECURE_COOKIE": "1",
                               "IPMCS_ALLOWED_ORIGINS": ORIGIN}).start()
        sys.path.insert(0, str(BACKEND))
        cls.addClassCleanup(sys.path.remove, str(BACKEND))
        from main import app
        from database import engine
        from fastapi.testclient import TestClient
        from auth_routes import create_account
        cls.addClassCleanup(engine.dispose)
        if Path(engine.url.database).resolve() != cls.database:
            raise RuntimeError("Database isolation failed.")
        cls.Client = TestClient
        cls.app = app
        cls.create = staticmethod(create_account)

    def setUp(self):
        self.client = self.Client(self.app, base_url=ORIGIN)
        self.addCleanup(self.client.close)
        config = patch.dict(os.environ, MAIL_ENV)
        config.start()
        self.addCleanup(config.stop)
        self.mail = []
        mock = patch("registration_routes.send_registration_email",
                     side_effect=lambda config, email, token: self.mail.append((email, token)))
        mock.start()
        self.addCleanup(mock.stop)

    def start(self, email, **extra):
        return self.client.post("/api/auth/registration/start", json={"email": email, **extra})

    def complete(self, token, password=SECRET, **extra):
        return self.client.post("/api/auth/registration/complete", json={
            "token": token, "display_name": "  کاربر آزمایشی  ", "password": password, **extra})

    def login(self, value, password=SECRET):
        return self.client.post("/api/auth/login", json={"username": value, "password": password})

    def test_feature_disabled_and_missing_configuration(self):
        with patch.dict(os.environ, {"IPMCS_EMAIL_REGISTRATION_ENABLED": "0"}):
            self.assertEqual(self.start("closed@example.test").status_code, 404)
            self.assertEqual(self.complete("x" * 43).status_code, 404)
        with patch.dict(os.environ, {"IPMCS_SMTP_PASSWORD": ""}):
            self.assertEqual(self.start("closed@example.test").status_code, 503)
        with patch.dict(os.environ, {"IPMCS_PUBLIC_ORIGIN": "https://unapproved.example.test"}):
            self.assertEqual(self.start("closed@example.test").status_code, 503)
        self.assertEqual(self.mail, [])

    def test_verified_enrollment_and_trial_access(self):
        from database import SessionLocal
        from models import PendingRegistration, UserAccount, UserSubscription
        from sqlalchemy import select
        email = "Owner+tag@EXAMPLE.test"
        response = self.start(email)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), {"status": "email_requested"})
        address, token = self.mail[-1]
        self.assertEqual(address, "Owner+tag@example.test")
        self.assertNotIn(token, response.text)
        with SessionLocal() as db:
            row = db.get(PendingRegistration, address)
            self.assertEqual(row.token_hash, hashlib.sha256(token.encode()).hexdigest())
            self.assertEqual(row.expires_at - row.requested_at, 1800)
            self.assertIsNone(db.scalar(select(UserAccount).where(UserAccount.email == address)))
        self.assertEqual(self.login(email).status_code, 401)
        self.assertEqual(self.complete(token, role="administrator").status_code, 422)
        self.assertEqual(self.complete("x"*43).status_code, 400)
        self.assertEqual(self.complete(token).status_code, 201)
        self.assertIsNone(self.client.cookies.get("ipmcs_session"))
        self.assertEqual(self.complete(token).status_code, 400)
        self.assertEqual(self.start(email).status_code, 202)
        self.assertEqual(len(self.mail), 1)
        with SessionLocal() as db:
            row = db.scalar(select(UserAccount).where(UserAccount.email == address))
            self.assertEqual(row.role, "member")
            self.assertEqual(row.display_name, "کاربر آزمایشی")
            self.assertNotEqual(row.password_hash, SECRET)
            grant = db.get(UserSubscription, row.id)
            self.assertEqual(grant.plan, "trial")
            self.assertEqual(grant.starts_at, row.email_verified_at)
            self.assertEqual(grant.expires_at - grant.starts_at, 604800)
            self.assertIsNone(db.get(PendingRegistration, address))
        login = self.login("owner+tag@example.test")
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login.json()["role"], "member")
        self.assertEqual(self.client.get("/api/projects").json(), [])
        self.assertEqual(self.client.get("/api/user-management/accounts").status_code, 403)

    def test_https_enrollment_retains_verified_trial_policy(self):
        from database import SessionLocal
        from models import UserAccount, UserSubscription
        from sqlalchemy import select
        email = "https-registration@example.test"
        settings = {
            "IPMCS_EMAIL_TRANSPORT": "sakoo_https",
            "IPMCS_SAKOO_API_KEY": "sakoo_em_synthetic_enrollment",
            "IPMCS_SAKOO_FROM": "noreply@notify.example.test",
            "IPMCS_SMTP_HOST": "",
            "IPMCS_SMTP_PASSWORD": "",
        }
        with patch.dict(os.environ, settings):
            self.assertEqual(self.start(email).status_code, 202)
            address, token = self.mail[-1]
            self.assertEqual(address, email)
            self.assertEqual(self.complete(token).status_code, 201)
            self.assertEqual(self.complete(token).status_code, 400)
            with SessionLocal() as db:
                user = db.scalar(select(UserAccount).where(UserAccount.email == email))
                grant = db.get(UserSubscription, user.id)
                self.assertEqual(user.role, "member")
                self.assertEqual(grant.plan, "trial")
                self.assertEqual(grant.expires_at - grant.starts_at, 604800)
            self.assertEqual(self.login(email).status_code, 200)

    def test_expired_rotated_and_throttled_proofs(self):
        from database import SessionLocal
        from models import PendingRegistration
        email = "rotation@example.test"
        self.assertEqual(self.start(email).status_code, 202)
        first = self.mail[-1][1]
        self.assertEqual(self.start(email.upper()).status_code, 202)
        self.assertEqual(len(self.mail), 1)
        with SessionLocal() as db:
            row = db.get(PendingRegistration, email)
            row.requested_at = int(time.time()) - 121
            db.commit()
        self.assertEqual(self.start(email).status_code, 202)
        second = self.mail[-1][1]
        self.assertNotEqual(second, first)
        self.assertEqual(self.complete(first).status_code, 400)
        with SessionLocal() as db:
            row = db.get(PendingRegistration, email)
            row.requested_at = int(time.time()) - 1801
            row.expires_at = int(time.time()) - 1
            db.commit()
        self.assertEqual(self.complete(second).status_code, 400)

    def test_existing_unverified_or_verified_email_never_claimed(self):
        from database import SessionLocal
        from models import UserAccount
        from sqlalchemy import select
        self.create("legacy-signup-test", "Legacy", SECRET)
        self.assertEqual(self.start("already@example.test").status_code, 202)
        proof = self.mail[-1][1]
        with SessionLocal() as db:
            row = db.scalar(select(UserAccount).where(UserAccount.username == "legacy-signup-test"))
            row.email = "already@example.test"
            db.commit()
        self.assertEqual(self.login("already@example.test").status_code, 401)
        self.assertEqual(self.complete(proof).status_code, 400)
        self.assertEqual(self.start("ALREADY@example.test").status_code, 202)
        self.assertEqual(len(self.mail), 1)
        self.assertEqual(self.login("legacy-signup-test").status_code, 200)

    def test_origin_validation_and_service_budget(self):
        self.assertEqual(self.start("bad-address").status_code, 422)
        self.assertEqual(self.start("x@example.test", password=SECRET).status_code, 422)
        response = self.client.post("/api/auth/registration/start", json={"email":"cross@example.test"},
                                    headers={"Origin":"https://evil.example"})
        self.assertEqual(response.status_code, 403)
        with patch("registration_routes.MAIL_LIMIT_PER_WINDOW", 0):
            self.assertEqual(self.start("budget@example.test").status_code, 202)
        self.assertEqual(self.mail, [])

    def test_parallel_completion_consumes_proof_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from database import SessionLocal
        from models import UserAccount
        from sqlalchemy import func, select
        email = "parallel@example.test"
        self.assertEqual(self.start(email).status_code, 202)
        token = self.mail[-1][1]

        def finish():
            with self.Client(self.app, base_url=ORIGIN) as client:
                return client.post("/api/auth/registration/complete", json={
                    "token": token, "display_name": "Parallel", "password": SECRET}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: finish(), range(2)))
        self.assertCountEqual(outcomes, [201, 400])
        with SessionLocal() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(UserAccount)
                                       .where(UserAccount.email == email)), 1)

    def test_transport_requires_tls_and_creates_fragment_link(self):
        from registration_email import load_mail_configuration, send_registration_email
        config = load_mail_configuration()
        self.assertNotIn(MAIL_ENV["IPMCS_SMTP_PASSWORD"], repr(config))
        token = "x" * 43
        with patch("registration_email.smtplib.SMTP") as smtp:
            connection = smtp.return_value.__enter__.return_value
            send_registration_email(config, "recipient@example.test", token)
            connection.starttls.assert_called_once()
            connection.login.assert_called_once_with(config.username, config.password)
            message = connection.send_message.call_args.args[0]
            self.assertIn(ORIGIN + "/register#token=" + token, message.get_content())
            calls = [call[0] for call in connection.method_calls]
            self.assertLess(calls.index("starttls"), calls.index("login"))
            self.assertLess(calls.index("login"), calls.index("send_message"))
        with patch.dict(os.environ, {"IPMCS_SMTP_MODE": "ssl", "IPMCS_SMTP_PORT": "465"}):
            ssl_config = load_mail_configuration()
            with patch("registration_email.smtplib.SMTP_SSL") as smtp:
                send_registration_email(ssl_config, "recipient@example.test", token)
                self.assertEqual(smtp.call_args.args[:2], (ssl_config.host, 465))

    def test_recovery_revokes_pending_proofs_without_changing_original(self):
        from database_admin import restore_copy
        from database import SessionLocal
        from models import PendingRegistration
        email = "recovery@example.test"
        self.assertEqual(self.start(email).status_code, 202)
        destination = self.folder / "recovered-registration.db"
        restore_copy(self.database, destination)
        with sqlite3.connect(destination) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_registrations").fetchone()[0], 0)
        with SessionLocal() as db:
            self.assertIsNotNone(db.get(PendingRegistration, email))


if __name__ == "__main__":
    unittest.main(verbosity=2)
