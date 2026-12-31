"""Isolated Google sign-in tests; no real provider credentials or network calls."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

BACKEND = Path(__file__).resolve().parents[1]
ORIGIN = "https://google-signin.example.test"
CLIENT_ID = "synthetic-client.apps.googleusercontent.com"
SECRET = "synthetic-password-for-test"
ENV = {
    "IPMCS_GOOGLE_LOGIN_ENABLED": "1",
    "IPMCS_GOOGLE_CLIENT_ID": CLIENT_ID,
    "IPMCS_GOOGLE_CLIENT_SECRET": "synthetic-client-secret",
    "IPMCS_PUBLIC_ORIGIN": ORIGIN,
}


class GoogleSignInTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        cls.temp = tempfile.TemporaryDirectory(prefix="ipmcs_google_")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.database = cls.folder / "google.db"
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
        cls.Client, cls.app = TestClient, app
        cls.create = staticmethod(create_account)

    def setUp(self):
        self.client = self.Client(self.app, base_url=ORIGIN)
        self.addCleanup(self.client.close)
        settings = patch.dict(os.environ, ENV)
        settings.start()
        self.addCleanup(settings.stop)

    def start(self, client=None):
        response = (client or self.client).post("/api/auth/google/start")
        self.assertEqual(response.status_code, 200, response.text)
        url = urlsplit(response.json()["authorization_url"])
        self.assertEqual(url.netloc, "accounts.google.com")
        return response, {k: v[0] for k, v in parse_qs(url.query).items()}

    def callback(self, state, client=None, **params):
        return (client or self.client).get("/api/auth/google/callback",
            params={"state": state, **params}, follow_redirects=False)

    def expect_outcome(self, response, status):
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], ORIGIN + "/#google=" + status)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")

    def sign_in(self, subject, email, client=None, name="کاربر گوگل", status="success"):
        from google_identity import VerifiedGoogleIdentity
        _, data = self.start(client)
        with patch("google_routes.authenticate_google_code",
                   return_value=VerifiedGoogleIdentity(subject, email, name)) as exchange:
            response = self.callback(data["state"], client, code="synthetic-code")
            self.expect_outcome(response, status)
            exchange.assert_called_once()
            args = exchange.call_args.args
            self.assertEqual(args[3], hashlib.sha256(data["nonce"].encode()).hexdigest())
            self.assertNotIn(ENV["IPMCS_GOOGLE_CLIENT_SECRET"], response.text)
        return response

    def test_disabled_bad_config_and_origin(self):
        with patch.dict(os.environ, {"IPMCS_GOOGLE_LOGIN_ENABLED": "0"}):
            self.assertEqual(self.client.post("/api/auth/google/start").status_code, 404)
            self.assertEqual(self.callback("x"*43, code="x").status_code, 404)
        with patch.dict(os.environ, {"IPMCS_GOOGLE_CLIENT_SECRET": ""}):
            self.assertEqual(self.client.post("/api/auth/google/start").status_code, 503)
        with patch.dict(os.environ, {"IPMCS_PUBLIC_ORIGIN": "https://not-approved.example.test"}):
            self.assertEqual(self.client.post("/api/auth/google/start").status_code, 503)
        bad = self.client.post("/api/auth/google/start", headers={"Origin": "https://evil.example"})
        self.assertEqual(bad.status_code, 403)

    def test_pkce_state_nonce_and_browser_binding(self):
        from database import SessionLocal
        from models import GoogleOAuthFlow
        response, data = self.start()
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("secure", cookie)
        self.assertIn("samesite=lax", cookie)
        self.assertIn("path=/api/auth/google", cookie)
        self.assertEqual(data["scope"], "openid email profile")
        self.assertEqual(data["redirect_uri"], ORIGIN + "/api/auth/google/callback")
        self.assertEqual(data["code_challenge_method"], "S256")
        self.assertNotIn("client_secret", data)
        with SessionLocal() as db:
            row = db.get(GoogleOAuthFlow, hashlib.sha256(data["state"].encode()).hexdigest())
            self.assertIsNotNone(row)
            self.assertEqual(row.browser_hash, hashlib.sha256(
                self.client.cookies.get("ipmcs_google_flow").encode()).hexdigest())
            self.assertEqual(row.nonce_hash, hashlib.sha256(data["nonce"].encode()).hexdigest())
            challenge = base64.urlsafe_b64encode(hashlib.sha256(
                row.code_verifier.encode()).digest()).decode().rstrip("=")
            self.assertEqual(data["code_challenge"], challenge)
            self.assertNotIn(row.code_verifier, response.text)
            self.assertEqual(row.expires_at - row.requested_at, 600)
        with self.Client(self.app, base_url=ORIGIN) as other, patch("google_routes.authenticate_google_code") as exchange:
            self.expect_outcome(self.callback(data["state"], other, code="x"), "failed")
            exchange.assert_not_called()
        with patch("google_routes.authenticate_google_code") as exchange:
            self.expect_outcome(self.callback(data["state"], error="access_denied"), "canceled")
            exchange.assert_not_called()
        with SessionLocal() as db:
            self.assertIsNone(db.get(GoogleOAuthFlow, hashlib.sha256(data["state"].encode()).hexdigest()))

    def test_replaced_expired_and_replayed_flows(self):
        from database import SessionLocal
        from models import GoogleOAuthFlow
        _, old = self.start()
        _, current = self.start()
        with SessionLocal() as db:
            self.assertIsNone(db.get(GoogleOAuthFlow, hashlib.sha256(old["state"].encode()).hexdigest()))
            row = db.get(GoogleOAuthFlow, hashlib.sha256(current["state"].encode()).hexdigest())
            row.requested_at = int(time.time()) - 601
            row.expires_at = int(time.time()) - 1
            db.commit()
        with patch("google_routes.authenticate_google_code") as exchange:
            self.expect_outcome(self.callback(current["state"], code="x"), "failed")
            exchange.assert_not_called()
        _, data = self.start()
        browser = self.client.cookies.get("ipmcs_google_flow")
        from google_identity import GoogleSignInError
        with patch("google_routes.authenticate_google_code", side_effect=GoogleSignInError()) as exchange:
            self.expect_outcome(self.callback(data["state"], code="x"), "failed")
            self.client.cookies.set("ipmcs_google_flow", browser, domain="google-signin.example.test",
                                    path="/api/auth/google")
            self.expect_outcome(self.callback(data["state"], code="x"), "failed")
            exchange.assert_called_once()

    def test_new_account_trial_session_and_existing_identity(self):
        from database import SessionLocal
        from models import UserAccount, UserIdentity, UserSubscription
        from sqlalchemy import select
        from auth_routes import EXTERNAL_ONLY_PASSWORD
        response = self.sign_in("subject-new", "google-new@gmail.com")
        self.assertIn("samesite=strict", response.headers["set-cookie"].lower())
        session = self.client.cookies.get("ipmcs_session")
        self.assertEqual(self.client.get("/api/auth/me").json()["role"], "member")
        self.assertEqual(self.client.get("/api/projects").json(), [])
        self.assertEqual(self.client.get("/api/user-management/accounts").status_code, 403)
        with SessionLocal() as db:
            user = db.scalar(select(UserAccount).where(UserAccount.email == "google-new@gmail.com"))
            uid, username = user.id, user.username
            self.assertEqual(user.password_hash, EXTERNAL_ONLY_PASSWORD)
            link = db.scalar(select(UserIdentity).where(UserIdentity.user_id == uid))
            self.assertEqual(link.subject, "subject-new")
            grant = db.get(UserSubscription, uid)
            start = grant.starts_at
            self.assertEqual(grant.plan, "trial")
            self.assertEqual(grant.expires_at - start, 604800)
        for _ in range(6):
            result = self.client.post("/api/auth/login",
                json={"username": username, "password": EXTERNAL_ONLY_PASSWORD})
            self.assertEqual(result.status_code, 401)
        self.sign_in("subject-new", "changed@gmail.com")
        self.assertNotEqual(self.client.cookies.get("ipmcs_session"), session)
        with SessionLocal() as db:
            self.assertEqual(db.get(UserAccount, uid).email, "google-new@gmail.com")
            self.assertEqual(db.get(UserAccount, uid).failed_attempts, 0)
            self.assertEqual(db.get(UserSubscription, uid).starts_at, start)

    def test_parallel_callback_is_one_use_and_cancels_pending_email(self):
        from concurrent.futures import ThreadPoolExecutor
        from database import SessionLocal
        from models import PendingRegistration, UserAccount
        from google_identity import VerifiedGoogleIdentity
        from sqlalchemy import func, select
        email = "parallel-google@gmail.com"
        with SessionLocal() as db:
            now = int(time.time())
            db.add(PendingRegistration(email=email, token_hash="0"*64,
                                       requested_at=now, expires_at=now+1800))
            db.commit()
        _, data = self.start()
        browser = self.client.cookies.get("ipmcs_google_flow")

        def finish():
            with self.Client(self.app, base_url=ORIGIN) as client:
                client.cookies.set("ipmcs_google_flow", browser, domain="google-signin.example.test",
                                   path="/api/auth/google")
                return self.callback(data["state"], client, code="race").headers["location"]

        with patch("google_routes.authenticate_google_code",
                   return_value=VerifiedGoogleIdentity("subject-parallel", email, "Parallel")) as exchange:
            with ThreadPoolExecutor(max_workers=2) as pool:
                locations = list(pool.map(lambda _: finish(), range(2)))
            exchange.assert_called_once()
        self.assertCountEqual(locations, [ORIGIN + "/#google=success", ORIGIN + "/#google=failed"])
        with SessionLocal() as db:
            self.assertIsNone(db.get(PendingRegistration, email))
            self.assertEqual(db.scalar(select(func.count()).select_from(UserAccount)
                                       .where(UserAccount.email == email)), 1)

    def test_existing_email_is_not_linked_and_old_account_is_untouched(self):
        from database import SessionLocal
        from models import UserAccount, UserIdentity
        from sqlalchemy import select
        self.create("google-conflict-local", "Local", SECRET)
        with SessionLocal() as db:
            user = db.scalar(select(UserAccount).where(UserAccount.username == "google-conflict-local"))
            uid = user.id
            user.email = "existing@gmail.com"
            user.email_verified_at = int(time.time())
            db.commit()
        self.sign_in("unlinked-subject", "existing@gmail.com", status="existing-account")
        self.assertIsNone(self.client.cookies.get("ipmcs_session"))
        self.assertEqual(self.client.post("/api/auth/login",
            json={"username": "google-conflict-local", "password": SECRET}).status_code, 200)
        with SessionLocal() as db:
            self.assertIsNone(db.scalar(select(UserIdentity).where(UserIdentity.user_id == uid)))

    def test_expired_disabled_identity_and_previous_browser_session(self):
        from database import SessionLocal
        from models import UserAccount, UserSession, UserSubscription
        from sqlalchemy import select
        self.create("google-old-local", "Local", SECRET)
        self.assertEqual(self.client.post("/api/auth/login",
                          json={"username":"google-old-local","password":SECRET}).status_code, 200)
        old_session = self.client.cookies.get("ipmcs_session")
        self.sign_in("subject-expire", "google-expire@gmail.com")
        self.assertNotEqual(self.client.cookies.get("ipmcs_session"), old_session)
        with SessionLocal() as db:
            self.assertIsNone(db.get(UserSession, hashlib.sha256(old_session.encode()).hexdigest()))
            user = db.scalar(select(UserAccount).where(UserAccount.email == "google-expire@gmail.com"))
            uid = user.id
            grant = db.get(UserSubscription, uid)
            grant.starts_at = int(time.time()) - 604801
            grant.expires_at = int(time.time()) - 1
            db.commit()
        with self.Client(self.app, base_url=ORIGIN) as other:
            self.sign_in("subject-expire", "google-expire@gmail.com", other, status="expired")
            self.assertIsNone(other.cookies.get("ipmcs_session"))
            with SessionLocal() as db:
                db.get(UserAccount, uid).is_active = False
                db.commit()
            self.sign_in("subject-expire", "google-expire@gmail.com", other, status="unavailable")
            self.assertIsNone(other.cookies.get("ipmcs_session"))

    def test_claim_validation_and_real_signature_audience_expiry(self):
        # A synthetic key pair exercises Google's actual verification library.
        # Only Google's certificate HTTP transport is substituted, not the
        # verification function or cryptographic signature check.
        from datetime import datetime, timezone, timedelta
        from types import SimpleNamespace
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        from google.auth import crypt, jwt
        from google_identity import (load_google_configuration, verify_id_token,
                                     validate_verified_claims, GoogleSignInError)
        config = load_google_configuration()
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = datetime.now(timezone.utc)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic.test")])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(private.public_key()).serial_number(1)
                .not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=1)).sign(private, hashes.SHA256()))
        key_pem = private.private_bytes(serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        signer = crypt.RSASigner.from_string(key_pem, key_id="synthetic")
        certificate = cert.public_bytes(serialization.Encoding.PEM).decode()
        nonce = "n"*43
        expected = hashlib.sha256(nonce.encode()).hexdigest()
        claims = {"sub":"synthetic-subject", "iss":"https://accounts.google.com",
                  "aud":CLIENT_ID, "email":"signed@gmail.com", "email_verified":True,
                  "nonce":nonce, "name":"Signed", "iat":int(time.time())-1,
                  "exp":int(time.time())+300}
        with patch("google_identity.GoogleRequest") as factory:
            factory.return_value.return_value = SimpleNamespace(status=200,
                data=json.dumps({"synthetic":certificate}).encode())
            def verify(payload):
                token = jwt.encode(signer, payload)
                return validate_verified_claims(config, verify_id_token(config, token.decode()), expected)
            self.assertEqual(verify(claims).subject, "synthetic-subject")
            for change in ({"aud":"wrong-client"}, {"iss":"https://evil.example"},
                           {"exp":int(time.time())-1}, {"nonce":"z"*43},
                           {"email_verified":False}, {"email":"unhosted@example.test"},
                           {"azp":"wrong-presenter"}):
                with self.subTest(change=change), self.assertRaises(GoogleSignInError):
                    verify({**claims, **change})
            self.assertEqual(verify({**claims, "email":"hosted@example.test", "hd":"example.test"}).email,
                             "hosted@example.test")
            token = jwt.encode(signer, claims).decode()
            header, payload, signature = token.split(".")
            # Change a significant signature byte rather than base64 padding bits.
            tampered = ".".join((header, payload, ("A" if signature[0] != "A" else "B") + signature[1:]))
            with self.assertRaises(GoogleSignInError):
                verify_id_token(config, tampered)

    def test_exchange_uses_fixed_endpoint_pkce_and_no_redirect(self):
        from google_identity import exchange_id_token, load_google_configuration, GoogleSignInError, TOKEN_ENDPOINT
        config = load_google_configuration()
        with patch("google_identity.requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"id_token":"synthetic-id", "access_token":"ignored"}
            self.assertEqual(exchange_id_token(config, "code", "verifier"), "synthetic-id")
            self.assertEqual(post.call_args.args[0], TOKEN_ENDPOINT)
            self.assertEqual(post.call_args.kwargs["data"]["code_verifier"], "verifier")
            self.assertEqual(post.call_args.kwargs["data"]["redirect_uri"], ORIGIN + "/api/auth/google/callback")
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            post.return_value.status_code = 302
            with self.assertRaises(GoogleSignInError):
                exchange_id_token(config, "code", "verifier")

    def test_recovery_clears_flow_and_global_limit_fails_closed(self):
        from database_admin import restore_copy
        from database import SessionLocal
        from models import GoogleOAuthFlow
        _, data = self.start()
        destination = self.folder / "recovered-google.db"
        restore_copy(self.database, destination)
        with sqlite3.connect(destination) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM google_oauth_flows").fetchone()[0], 0)
        with SessionLocal() as db:
            self.assertIsNotNone(db.get(GoogleOAuthFlow, hashlib.sha256(data["state"].encode()).hexdigest()))
        with patch("google_routes.MAX_PENDING_FLOWS", 0):
            self.assertEqual(self.client.post("/api/auth/google/start").status_code, 429)


if __name__ == "__main__":
    unittest.main(verbosity=2)
