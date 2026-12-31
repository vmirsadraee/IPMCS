"""Account entitlements and real SQLite upgrade tests; no live DB is used."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "synthetic-foundation-secret"
OLD_HEAD = "35e9c7a2d8b1"
NEW_HEAD = "2c8e1a95f7b3"


class AccountFoundationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        cls.temp = tempfile.TemporaryDirectory(prefix="ipmcs_foundation_")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.database = cls.folder / "fresh.db"
        os.environ["IPMCS_DB_PATH"] = str(cls.database)
        sys.path.insert(0, str(BACKEND))
        cls.addClassCleanup(sys.path.remove, str(BACKEND))
        from main import app
        from database import engine
        from fastapi.testclient import TestClient
        from auth_routes import create_account
        cls.addClassCleanup(engine.dispose)
        if Path(engine.url.database).resolve() != cls.database:
            raise RuntimeError("Database isolation failed.")
        cls.app = app
        cls.Client = TestClient
        cls.create = staticmethod(create_account)

    def setUp(self):
        self.client = self.Client(self.app)
        self.addCleanup(self.client.close)

    def login(self, username, client=None):
        return (client or self.client).post("/api/auth/login", json={"username": username, "password": SECRET})

    def test_existing_creation_paths_grant_permanent_access(self):
        from database import SessionLocal
        from models import UserAccount, UserSubscription
        from sqlalchemy import select
        self.create("foundation-admin", "Admin", SECRET, role="administrator")
        self.create("foundation-member", "Local member", SECRET)
        self.assertEqual(self.login("foundation-admin").status_code, 200)
        response = self.client.post("/api/user-management/accounts", json={
            "username": "foundation-panel", "display_name": "Panel member", "password": SECRET,
        })
        self.assertEqual(response.status_code, 201, response.text)
        with SessionLocal() as db:
            for username in ("foundation-admin", "foundation-member", "foundation-panel"):
                row = db.scalar(select(UserAccount).where(UserAccount.username == username))
                grant = db.get(UserSubscription, row.id)
                self.assertEqual(grant.plan, "permanent")
                self.assertIsNone(grant.expires_at)
                self.assertIsNone(row.email)
                self.assertIsNotNone(row.created_at)
        # Password reset must not replace the original entitlement.
        self.create("foundation-member", "Local member", SECRET, reset=True)
        self.assertEqual(self.login("foundation-panel").status_code, 200)

    def test_trial_expiry_blocks_login_and_existing_session_without_data_loss(self):
        from auth_routes import password_hash
        from database import SessionLocal
        from models import Project, ProjectMembership, UserAccount, UserSubscription
        from subscription_service import assign_initial_subscription, subscription_allows_access, TRIAL_SECONDS

        with SessionLocal() as db:
            account = UserAccount(username="foundation-trial", display_name="Trial", role="member",
                                  password_hash=password_hash(SECRET))
            db.add(account)
            now = int(time.time())
            grant = assign_initial_subscription(db, account, trial=True, now=now)
            db.flush()
            uid = account.id
            self.assertEqual(grant.expires_at - grant.starts_at, 604800)
            self.assertTrue(subscription_allows_access(db, uid, now=grant.expires_at - 1))
            self.assertFalse(subscription_allows_access(db, uid, now=grant.expires_at))
            self.assertFalse(subscription_allows_access(db, uid, now=grant.starts_at - 1))
            with self.assertRaises(ValueError):
                assign_initial_subscription(db, account, trial=True)
            db.commit()

        self.assertEqual(self.login("foundation-trial").status_code, 200)
        response = self.client.post("/api/projects", json={"code": "FOUNDATION-TRIAL", "name": "Trial project"})
        self.assertEqual(response.status_code, 200, response.text)
        pid = response.json()["id"]
        self.assertEqual(self.client.get("/api/projects").status_code, 200)
        with SessionLocal() as db:
            grant = db.get(UserSubscription, uid)
            now = int(time.time())
            grant.starts_at = now - TRIAL_SECONDS
            grant.expires_at = now
            db.commit()
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/projects").status_code, 401)
        self.assertEqual(self.client.post("/api/projects", json={
            "code": "EXPIRED-DENIED", "name": "Denied"}).status_code, 401)
        self.assertEqual(self.login("foundation-trial").status_code, 403)
        with SessionLocal() as db:
            self.assertIsNotNone(db.get(Project, pid))
            self.assertEqual(db.get(ProjectMembership, (pid, uid)).access_level, "owner")
            self.assertEqual(db.get(UserSubscription, uid).plan, "trial")

    def test_missing_entitlement_and_trial_administrator_fail_closed(self):
        from auth_routes import password_hash
        from database import SessionLocal
        from models import UserAccount
        from subscription_service import assign_initial_subscription
        with SessionLocal() as db:
            row = UserAccount(username="foundation-missing", display_name="Missing",
                              password_hash=password_hash(SECRET), role="member")
            db.add(row)
            db.commit()
            admin = UserAccount(username="foundation-invalid", display_name="Invalid",
                                password_hash=password_hash(SECRET), role="administrator")
            with self.assertRaises(ValueError):
                assign_initial_subscription(db, admin, trial=True)
        self.assertEqual(self.login("foundation-missing").status_code, 403)

    def test_identity_key_and_email_uniqueness(self):
        from sqlalchemy import select
        from sqlalchemy.exc import IntegrityError
        from database import SessionLocal
        from models import UserAccount, UserIdentity
        self.create("foundation-id-one", "One", SECRET)
        self.create("foundation-id-two", "Two", SECRET)
        with SessionLocal() as db:
            first = db.scalar(select(UserAccount).where(UserAccount.username == "foundation-id-one"))
            second = db.scalar(select(UserAccount).where(UserAccount.username == "foundation-id-two"))
            first.email = "Example@example.test"
            db.add(UserIdentity(user_id=first.id, provider="google", issuer="https://accounts.google.com",
                                subject="synthetic-subject"))
            db.commit()
            second.email = "example@example.test"
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()
            db.add(UserIdentity(user_id=second.id, provider="google", issuer="https://accounts.google.com",
                                subject="synthetic-subject"))
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_upgrade_preserves_legacy_accounts_and_foreign_keys(self):
        # Represent the referenced account tables at the previous head,
        # then run the actual new Alembic migration (not create_all).
        legacy = self.folder / "legacy.db"
        with sqlite3.connect(legacy) as db:
            db.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE user_accounts (
                    id INTEGER PRIMARY KEY, username VARCHAR(64) UNIQUE NOT NULL,
                    display_name VARCHAR(120) NOT NULL, password_hash VARCHAR(256) NOT NULL,
                    failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until BIGINT NOT NULL DEFAULT 0,
                    role VARCHAR(20) NOT NULL DEFAULT 'member', is_active BOOLEAN NOT NULL DEFAULT 1
                );
                CREATE TABLE projects (id INTEGER PRIMARY KEY);
                CREATE TABLE user_sessions (
                    token_hash VARCHAR(64) PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,
                    expires_at BIGINT NOT NULL
                );
                CREATE TABLE project_memberships (
                    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
                    user_id INTEGER REFERENCES user_accounts(id) ON DELETE CASCADE,
                    access_level VARCHAR(12) NOT NULL, PRIMARY KEY(project_id,user_id)
                );
                CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
                INSERT INTO alembic_version VALUES ('35e9c7a2d8b1');
                INSERT INTO user_accounts VALUES (1,'old-admin','Admin','unchanged-hash',0,0,'administrator',1);
                INSERT INTO user_accounts VALUES (2,'old-member','Member','unchanged-hash-2',4,90,'member',0);
                INSERT INTO projects VALUES (7);
                INSERT INTO user_sessions VALUES ('unchanged-session',1,9999999999);
                INSERT INTO project_memberships VALUES (7,2,'owner');
            """)
        env = {**os.environ, "IPMCS_DB_PATH": str(legacy)}
        result = subprocess.run([sys.executable, "-m", "alembic", "-c",
                                 str(BACKEND / "alembic.ini"), "upgrade", "head"],
                                cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with sqlite3.connect(legacy) as db:
            self.assertEqual(db.execute("SELECT version_num FROM alembic_version").fetchone()[0], NEW_HEAD)
            self.assertEqual(db.execute("SELECT username, role, is_active, failed_attempts, locked_until, password_hash FROM user_accounts ORDER BY id").fetchall(),
                             [("old-admin","administrator",1,0,0,"unchanged-hash"),
                              ("old-member","member",0,4,90,"unchanged-hash-2")])
            self.assertEqual(db.execute("SELECT user_id, plan, expires_at FROM user_subscriptions ORDER BY user_id").fetchall(),
                             [(1,"permanent",None),(2,"permanent",None)])
            self.assertEqual(db.execute("SELECT email, created_at FROM user_accounts ORDER BY id").fetchall(), [(None,None),(None,None)])
            self.assertEqual(db.execute("SELECT * FROM user_sessions").fetchall(), [("unchanged-session",1,9999999999)])
            self.assertEqual(db.execute("SELECT * FROM project_memberships").fetchall(), [(7,2,"owner")])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
