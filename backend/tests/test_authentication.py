"""Standalone authentication integration tests, isolated from the real DB."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest


class AuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        backend = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(backend))
        original = Path.cwd()
        temporary = tempfile.TemporaryDirectory(prefix="ipmcs_auth_test_")
        cls.addClassCleanup(temporary.cleanup)
        cls.addClassCleanup(os.chdir, original)
        os.chdir(temporary.name)
        os.environ["IPMCS_DB_PATH"] = str(Path(temporary.name) / "ipmcs.db")
        from main import app
        from database import engine
        from auth_routes import create_account
        cls.addClassCleanup(engine.dispose)
        assert Path(engine.url.database).resolve().parent == Path(temporary.name).resolve()
        cls.app = app
        from fastapi.testclient import TestClient
        cls.Client = TestClient
        cls.create = staticmethod(create_account)

    def setUp(self):
        self.client = self.Client(self.app)
        self.addCleanup(self.client.close)

    def login(self, username, password="synthetic-testing-secret"):
        return self.client.post("/api/auth/login", json={"username":username,"password":password})

    def test_all_domain_routes_require_session(self):
        # Exercise every registered operation, not just the login UI.
        import re
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        paths = self.app.openapi()["paths"]
        checked = 0
        for path, methods in paths.items():
            if not path.startswith("/api/") or path.startswith("/api/auth/") or path == "/api/health":
                continue
            url = re.sub(r"\{[^}]+\}", "1", path)
            for method in methods:
                if method in {"get","post","put","delete","patch"}:
                    response = self.client.request(method.upper(),url, json={} if method in {"post","put","patch"} else None)
                    self.assertEqual(response.status_code, 401, (method,url,response.text))
                    checked += 1
        self.assertGreaterEqual(checked,50)

    def test_login_cookie_and_revocation(self):
        from database import SessionLocal
        from models import UserAccount, UserSession
        from sqlalchemy import select
        self.create("account-a","Vahid Test","synthetic-testing-secret",role="administrator")
        self.assertEqual(self.login("account-a","wrong-password").status_code,401)
        response=self.login("ACCOUNT-A")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{"username":"account-a","display_name":"Vahid Test","role":"administrator"})
        cookie=response.headers["set-cookie"].lower()
        self.assertIn("httponly",cookie)
        self.assertIn("samesite=strict",cookie)
        self.assertIn("path=/api",cookie)
        self.assertNotIn("password",response.text)
        token=self.client.cookies.get("ipmcs_session")
        with SessionLocal() as db:
            user=db.scalar(select(UserAccount).where(UserAccount.username=="account-a"))
            self.assertNotEqual(user.password_hash,"synthetic-testing-secret")
            session=db.get(UserSession,hashlib.sha256(token.encode()).hexdigest())
            self.assertIsNotNone(session)
            self.assertNotEqual(session.token_hash,token)
        self.assertEqual(self.client.get("/api/auth/me").json()["username"],"account-a")
        self.assertEqual(self.client.get("/api/projects").status_code,200)
        self.assertEqual(self.client.get("/api/projects").headers["cache-control"],"no-store")
        self.assertEqual(self.client.post("/api/auth/logout").status_code,200)
        self.assertEqual(self.client.get("/api/projects").status_code,401)
        self.client.cookies.set("ipmcs_session",token,path="/api")
        self.assertEqual(self.client.get("/api/projects").status_code,401)

    def test_origin_guard_and_session_expiry(self):
        from database import SessionLocal
        from models import UserSession
        from sqlalchemy import update
        self.create("account-b","Test B","synthetic-testing-secret")
        self.assertEqual(self.client.post("/api/auth/login",json={"username":"account-b","password":"synthetic-testing-secret"},headers={"Origin":"http://evil.example"}).status_code,403)
        self.assertEqual(self.login("account-b").status_code,200)
        payload={"code":"AUTH-ORIGIN","name":"Auth test"}
        self.assertEqual(self.client.post("/api/projects",json=payload,headers={"Origin":"http://evil.example"}).status_code,403)
        self.assertEqual(self.client.post("/api/projects",json=payload,headers={"Origin":"http://localhost:5173","Sec-Fetch-Site":"same-origin"}).status_code,200)
        self.assertEqual(self.client.post("/api/auth/logout",headers={"Origin":"null"}).status_code,403)
        token=self.client.cookies.get("ipmcs_session")
        with SessionLocal() as db:
            db.execute(update(UserSession).where(UserSession.token_hash==hashlib.sha256(token.encode()).hexdigest()).values(expires_at=int(time.time())-1))
            db.commit()
        self.assertEqual(self.client.get("/api/projects").status_code,401)

    def test_lockout_and_cli_reset_revoke_sessions(self):
        self.create("account-c","Test C","synthetic-testing-secret")
        self.assertEqual(self.login("account-c").status_code,200)
        token=self.client.cookies.get("ipmcs_session")
        for _ in range(5):self.assertEqual(self.login("account-c","wrong").status_code,401)
        self.assertEqual(self.login("account-c").status_code,429)
        self.create("account-c","Test C","new-synthetic-testing-secret",reset=True)
        self.assertEqual(self.client.get("/api/auth/me").status_code,401)
        self.assertEqual(self.login("account-c").status_code,401)
        self.assertEqual(self.login("account-c","new-synthetic-testing-secret").status_code,200)
        self.assertNotEqual(self.client.cookies.get("ipmcs_session"),token)

    def test_own_profile_password_and_lockout(self):
        from database import SessionLocal
        from models import UserAccount, UserSession, AccountAuditEvent
        from sqlalchemy import select
        old="synthetic-testing-secret"
        new="synthetic-new-password"
        self.create("profile-user","Profile Original",old)
        self.create("profile-other","Other Person",old)
        other=self.Client(self.app)
        self.addCleanup(other.close)
        self.assertEqual(other.post("/api/auth/login",json={"username":"profile-other","password":old}).status_code,200)
        # New auth endpoints are protected even though they are excluded from the domain-route loop.
        for path,body in (("profile",{"display_name":"Invented"}),("password",{"current_password":old,"new_password":new})):
            self.assertEqual(self.client.put("/api/auth/"+path,json=body).status_code,401)
        self.assertEqual(self.login("profile-user").status_code,200)
        self.assertEqual(self.client.put("/api/auth/profile",json={"display_name":"  نام جدید  "}).json(),
                         {"username":"profile-user","display_name":"نام جدید","role":"member"})
        self.assertEqual(self.client.get("/api/auth/me").json()["display_name"],"نام جدید")
        self.assertEqual(other.get("/api/auth/me").json()["display_name"],"Other Person")
        for payload in ({"display_name":" "},{"display_name":"No","role":"administrator"},{"display_name":"No","username":"profile-other"}):
            self.assertEqual(self.client.put("/api/auth/profile",json=payload).status_code,422)
        self.assertEqual(self.client.put("/api/auth/profile",json={"display_name":"No"},headers={"Origin":"http://evil.example"}).status_code,403)
        token=self.client.cookies.get("ipmcs_session")
        for _ in range(5):
            self.assertEqual(self.client.put("/api/auth/password",json={"current_password":"wrong","new_password":new}).status_code,403)
        self.assertEqual(self.client.get("/api/auth/me").status_code,200)
        self.assertEqual(self.client.put("/api/auth/password",json={"current_password":old,"new_password":new}).status_code,429)
        with SessionLocal() as db:
            row=db.scalar(select(UserAccount).where(UserAccount.username=="profile-user"))
            row.locked_until=int(time.time())-1;db.commit()
        self.assertEqual(self.client.put("/api/auth/password",json={"current_password":old,"new_password":old}).status_code,422)
        bad=self.client.put("/api/auth/password",json={"current_password":old,"new_password":"tiny-secret"})
        self.assertEqual(bad.status_code,422)
        self.assertNotIn(old,bad.text)
        self.assertNotIn("tiny-secret",bad.text)
        response=self.client.put("/api/auth/password",json={"current_password":old,"new_password":new})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json(),{"status":"password_changed"})
        self.assertEqual(self.client.get("/api/auth/me").status_code,401)
        self.client.cookies.set("ipmcs_session",token,path="/api")
        self.assertEqual(self.client.get("/api/auth/me").status_code,401)
        self.assertEqual(other.get("/api/auth/me").status_code,200)
        self.assertEqual(self.login("profile-user",old).status_code,401)
        self.assertEqual(self.login("profile-user",new).status_code,200)
        with SessionLocal() as db:
            history=db.scalars(select(AccountAuditEvent).where(AccountAuditEvent.target=="profile-user").order_by(AccountAuditEvent.id)).all()
            self.assertEqual([r.action for r in history],["account_created","profile_changed","password_changed"])
            self.assertTrue(all(r.actor in ("local CLI","profile-user") for r in history))
            self.assertEqual(len(db.scalars(select(UserSession).join(UserAccount).where(UserAccount.username=="profile-other")).all()),1)
        # Global administrator can change their own password without CLI.
        self.create("profile-admin","Administrator",old,role="administrator")
        self.assertEqual(self.login("profile-admin").status_code,200)
        self.assertEqual(self.client.put("/api/auth/password",json={"current_password":old,"new_password":new}).status_code,200)
        self.assertEqual(self.login("profile-admin",new).json()["role"],"administrator")

    def test_account_creation_requires_password_policy(self):
        with self.assertRaises(ValueError):self.create("account-d","Test D","short")
        with self.assertRaises(ValueError):self.create("bad username","Test D","synthetic-testing-secret")
        self.create("account-d","Test D","synthetic-testing-secret")
        with self.assertRaises(ValueError):self.create("account-d","Test D","synthetic-testing-secret")
        self.assertEqual(self.login("unknown-user").status_code,401)


if __name__=="__main__":
    unittest.main(verbosity=2)
