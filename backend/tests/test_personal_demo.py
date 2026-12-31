"""Isolated end-to-end demo cloning: no real user/template data or network."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
PASSWORD = "temporary-demo-test-password"


class PersonalDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run standalone.")
        cls.temp = tempfile.TemporaryDirectory(prefix="ipmcs_personal_demo_")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.db_path = cls.folder / "test.db"
        env = patch.dict(os.environ, {"IPMCS_DB_PATH": str(cls.db_path), "IPMCS_SECURE_COOKIE": "0"})
        env.start()
        cls.addClassCleanup(env.stop)
        sys.path.insert(0, str(BACKEND))
        cls.addClassCleanup(sys.path.remove, str(BACKEND))
        from database import engine, SessionLocal
        from main import app
        from auth_routes import create_account
        from fastapi.testclient import TestClient
        from baseline_service import digest_of
        from demo_routes import select_project_rows
        from demo_template import FORMAT, SOURCE_REVISION, SOURCE_CODE, read_template
        cls.addClassCleanup(engine.dispose)
        assert Path(engine.url.database).resolve() == cls.db_path
        cls.app = app
        cls.Client = TestClient
        cls.create_account = staticmethod(create_account)
        cls.session = SessionLocal
        cls.digest = staticmethod(digest_of)
        cls.read_template = staticmethod(read_template)
        cls.rows = staticmethod(select_project_rows)
        create_account("demo-admin", "Admin", PASSWORD, role="administrator")
        admin = TestClient(app)
        cls.addClassCleanup(admin.close)
        cls.admin = admin
        assert admin.post("/api/auth/login", json={"username": "demo-admin", "password": PASSWORD}).status_code == 200

        def request(method, path, data=None, status=200):
            r = admin.request(method, path, **({"json": data} if data is not None else {}))
            assert r.status_code == status, r.text
            return r.json()

        # Build a synthetic source using real domain APIs, including quantity,
        # actuals, immutable schedule/observation, resource allocation and budget.
        from datetime import datetime, timezone, timedelta
        from calendar_service import date_from_working_day_offset
        start = date_from_working_day_offset(datetime.now(timezone.utc).date() - timedelta(days=20), 0)
        pid = request("POST", "/api/projects", {"code": SOURCE_CODE, "name": "Synthetic reservoir",
                                               "start_date": start.isoformat()})["id"]
        cls.source = pid
        root = request("POST", "/api/tasks", {"project_id": pid, "code": "ROOT", "name": "Root", "weight": 100})["id"]
        a = request("POST", "/api/tasks", {"project_id": pid, "parent_task_id": root, "code": "A", "name": "Excavate",
                    "weight": 60, "progress": 50, "duration": 3, "planned_start": start.isoformat()})["id"]
        b = request("POST", "/api/tasks", {"project_id": pid, "parent_task_id": root, "code": "B", "name": "Concrete",
                    "weight": 40, "progress_type": "quantity", "duration": 2,
                    "planned_start": date_from_working_day_offset(start, 3).isoformat()})["id"]
        request("POST", "/api/task-dependencies", {"predecessor_task_id": a, "successor_task_id": b,
                                                  "dependency_type": "FS", "lag_days": 0})
        quantity = request("POST", "/api/task-quantities", {"task_id": b, "unit": "m3", "original_quantity": 100,
                                                "planned_quantity": 100, "actual_quantity": 25})
        request("PUT", f"/api/task-quantities/{quantity['id']}", {"actual_quantity": 30})
        execution = request("POST", f"/api/tasks/{b}/execution-reports", {
            "task_id": b, "report_date": start.isoformat(), "period_quantity": 5,
        }, 201)
        request("PUT", f"/api/execution-reports/{execution['id']}", {"period_quantity": 7, "reason": "Correction"})
        request("POST", f"/api/tasks/{b}/execution-constraints", {
            "constraint_type": "materials", "description": "Synthetic constraint",
        }, 201)
        from models import ProjectCalendarException
        with SessionLocal() as db:
            db.add(ProjectCalendarException(project_id=pid, exception_date=start,
                                            is_working_day=False, name="Synthetic exception"))
            db.commit()
        base = f"/api/projects/{pid}"
        sched = base + "/schedule-baselines"
        review = request("GET", sched + "/preview")
        request("POST", sched, {"source": "recorded", "title": "Original", "reason": "Synthetic",
                               "expected_digest": review["digest"], "expected_latest_version": 0}, 201)
        curve = request("GET", sched + "/1/progress-curve")
        request("POST", sched + "/1/progress-observations", {"expected_digest": curve["review_digest"], "note": "Original"}, 201)
        # One additional observation exercises the embedded prior-observation ID.
        request("PUT", f"/api/tasks/{a}", {"progress": 60})
        curve = request("GET", sched + "/1/progress-curve")
        request("POST", sched + "/1/progress-observations", {"expected_digest": curve["review_digest"], "note": "Correction"}, 201)
        res = base + "/resources"
        request("PUT", res + "/settings", {"currency": "IRR"})
        r = request("POST", res + "/catalog", {"code": "STEEL", "name": "Steel", "unit": "t", "category": "material"}, 201)
        plan = request("POST", res + "/plans", {"task_id": a, "resource_id": r["id"], "quantity": "60", "rate": "340000000"}, 201)
        review = request("GET", base + "/cost-budgets/preview")
        request("POST", base + "/cost-budgets", {"title": "Budget", "reason": "Synthetic",
                "expected_digest": review["digest"], "expected_latest_version": 0, "allow_partial": True}, 201)
        request("POST", res + f"/plans/{plan['id']}/usage", {"usage_date": datetime.now(timezone.utc).date().isoformat(),
                            "reference": "INV", "quantity": "24", "rate": "350000000"}, 201)
        with SessionLocal() as db:
            cls.source_rows = select_project_rows(db.connection(), pid)
        cls.payload = {"format": FORMAT, "schema_revision": SOURCE_REVISION,
                       "project_code": SOURCE_CODE, "tables": cls.source_rows}
        cls.template = cls.folder / "synthetic.json"
        cls.checksum = digest_of(cls.payload)
        cls.template.write_text(json.dumps({"payload": cls.payload, "sha256": cls.checksum}), encoding="utf-8")
        read_template(cls.template, cls.checksum)
        cls.template_env = {"IPMCS_DEMO_ENABLED": "1", "IPMCS_DEMO_TEMPLATE_PATH": str(cls.template),
                            "IPMCS_DEMO_TEMPLATE_SHA256": cls.checksum}

    def setUp(self):
        env = patch.dict(os.environ, self.template_env)
        env.start()
        self.addCleanup(env.stop)

    def client(self, username, *, create=True):
        if create:
            self.create_account(username, username, PASSWORD)
        c = self.Client(self.app)
        self.addCleanup(c.close)
        self.assertEqual(c.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code, 200)
        return c

    def request(self, client, method, path, data=None, status=200):
        response = client.request(method, path, **({"json": data} if data is not None else {}))
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def compare_source(self):
        with self.session() as db:
            self.assertEqual(self.rows(db.connection(), self.source), self.source_rows)
            self.assertEqual(db.connection().exec_driver_sql("PRAGMA foreign_key_check").fetchall(), [])

    def test_independent_copies_preserve_frozen_history_and_delete_only_own(self):
        a = self.client("demo-owner-a")
        b = self.client("demo-owner-b")
        normal = self.request(a, "POST", "/api/projects", {"code": "NORMAL", "name": "Normal"})["id"]
        self.assertEqual(self.request(a, "GET", "/api/demo-project"), {"available": True, "project": None})
        x = self.request(a, "POST", "/api/demo-project", status=201)
        y = self.request(b, "POST", "/api/demo-project", status=201)
        self.assertNotEqual(x["id"], y["id"])
        self.assertNotEqual(x["instance_id"], y["instance_id"])
        self.assertEqual({p["id"] for p in self.request(a, "GET", "/api/projects")}, {normal, x["id"]})
        self.assertEqual({p["id"] for p in self.request(b, "GET", "/api/projects")}, {y["id"]})
        self.request(b, "GET", f"/api/projects/{x['id']}/wbs", status=404)
        self.request(b, "DELETE", "/api/demo-project/" + x["instance_id"], status=404)
        self.request(a, "POST", "/api/demo-project", status=409)
        self.request(a, "DELETE", f"/api/projects/{x['id']}", status=409)
        self.request(a, "PUT", f"/api/user-management/projects/{x['id']}/members",
                     {"username": "demo-owner-b", "access_level": "viewer"}, 403)
        self.request(self.admin, "PUT", f"/api/user-management/projects/{x['id']}/members",
                     {"username": "demo-owner-b", "access_level": "viewer"}, 403)
        self.assertEqual(self.request(a, "GET", f"/api/user-management/projects/{x['id']}/members")["grantable"], [])
        from manage_users import change_membership
        with self.assertRaisesRegex(ValueError, "Personal example"):
            change_membership("demo-owner-b", x["code"], level="viewer")
        with self.assertRaisesRegex(ValueError, "Project does not exist"):
            change_membership("demo-owner-b", "missing-project")
        for client, example in [(a, x), (b, y)]:
            base = f"/api/projects/{example['id']}"
            report = self.request(client, "GET", base + "/management-report")
            self.assertEqual(report["cost"]["actual_cost"], "8400000000.00")
            self.assertEqual(report["budget_comparison"]["summary"]["budget_cost"], "20400000000.00")
            baseline = self.request(client, "GET", base + "/schedule-baselines/1")
            self.assertTrue(all(r["status"] == "matched" for r in baseline["comparison"]["rows"]))
            self.assertEqual(self.digest(baseline["snapshot"]), baseline["digest"])
            observations = self.request(client, "GET", base + "/schedule-baselines/1/progress-curve")["observations"]
            # Chart observations collapse same-day corrections to the last
            # value; persisted history retains both records.
            self.assertEqual(len(observations), 1)
            with self.session() as db:
                cloned = self.rows(db.connection(), example["id"])
                self.assertEqual({k: len(v) for k, v in cloned.items()},
                                 {k: len(v) for k, v in self.source_rows.items()})
                self.assertTrue({r["id"] for r in cloned["tasks"]}.isdisjoint({r["id"] for r in self.source_rows["tasks"]}))
                obs = cloned["project_baseline_progress_observations"]
                snap = json.loads(obs[1]["snapshot"])
                self.assertEqual(snap["previous_observation_id"], obs[0]["id"])
                self.assertEqual(snap["baseline_digest"], cloned["project_schedule_baselines"][0]["digest"])
        with self.session() as db:
            b_before = self.rows(db.connection(), y["id"])
            a_task = next(r["id"] for r in self.rows(db.connection(), x["id"])["tasks"] if r["code"] == "A")
        self.request(a, "PUT", f"/api/tasks/{a_task}", {"progress": 75})
        with self.session() as db:
            self.assertEqual(self.rows(db.connection(), y["id"]), b_before)
        self.request(a, "DELETE", "/api/demo-project/" + x["instance_id"])
        self.assertEqual(self.request(a, "GET", "/api/projects")[0]["id"], normal)
        self.request(a, "GET", f"/api/projects/{x['id']}/wbs", status=404)
        with self.session() as db:
            self.assertEqual(self.rows(db.connection(), y["id"]), b_before)
            self.assertEqual(sum(map(len, self.rows(db.connection(), x["id"]).values())), 0)
        self.compare_source()

    def test_concurrent_creation_and_stale_removal(self):
        c = self.client("demo-concurrent")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: c.post("/api/demo-project"), range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [201, 409])
        old = next(r.json() for r in results if r.status_code == 201)
        self.request(c, "DELETE", "/api/demo-project/" + old["instance_id"])
        new = self.request(c, "POST", "/api/demo-project", status=201)
        self.request(c, "DELETE", "/api/demo-project/" + old["instance_id"], status=404)
        self.assertEqual(self.request(c, "GET", "/api/demo-project")["project"], new)
        self.compare_source()

    def test_disabled_missing_corrupt_and_untrusted_origin(self):
        c = self.client("demo-disabled")
        anon = self.Client(self.app)
        self.addCleanup(anon.close)
        for method, path in [("GET", "/api/demo-project"), ("POST", "/api/demo-project"),
                             ("DELETE", "/api/demo-project/" + "0"*32)]:
            self.request(anon, method, path, status=401)
        self.assertEqual(c.post("/api/demo-project", headers={"Origin": "https://other.example.test"}).status_code, 403)
        for overrides in [{"IPMCS_DEMO_ENABLED": "0"}, {"IPMCS_DEMO_TEMPLATE_SHA256": "0"*64},
                          {"IPMCS_DEMO_TEMPLATE_PATH": str(self.folder / "missing")}]:
            with patch.dict(os.environ, overrides):
                self.assertEqual(self.request(c, "GET", "/api/demo-project"), {"available": False, "project": None})
                self.request(c, "POST", "/api/demo-project", status=503)
        copy = deepcopy(self.payload)
        copy["tables"]["tasks"][0]["project_id"] = 987654
        path = self.folder / "foreign.json"
        digest = self.digest(copy)
        path.write_text(json.dumps({"payload": copy, "sha256": digest}))
        with patch.dict(os.environ, {"IPMCS_DEMO_TEMPLATE_PATH": str(path), "IPMCS_DEMO_TEMPLATE_SHA256": digest}):
            self.request(c, "POST", "/api/demo-project", status=503)
        self.assertEqual(self.request(c, "GET", "/api/projects"), [])
        self.compare_source()

    def test_removal_even_when_template_disabled(self):
        c = self.client("demo-disable-removal")
        item = self.request(c, "POST", "/api/demo-project", status=201)
        with patch.dict(os.environ, {"IPMCS_DEMO_ENABLED": "0"}):
            self.assertEqual(self.request(c, "GET", "/api/demo-project"), {"available": False, "project": item})
            self.request(c, "DELETE", "/api/demo-project/" + item["instance_id"])
        self.compare_source()

    def test_trial_expiry_denies_mutation_but_keeps_example(self):
        from sqlalchemy import select
        from models import UserAccount, UserSubscription
        from subscription_service import TRIAL_SECONDS
        import time
        c = self.client("demo-trial")
        with self.session() as db:
            user = db.scalar(select(UserAccount).where(UserAccount.username == "demo-trial"))
            uid = user.id
            sub = db.get(UserSubscription, uid)
            now = int(time.time())
            sub.plan = "trial"
            sub.starts_at = now
            sub.expires_at = now + TRIAL_SECONDS
            db.commit()
        item = self.request(c, "POST", "/api/demo-project", status=201)
        with self.session() as db:
            sub = db.get(UserSubscription, uid)
            sub.starts_at = now - TRIAL_SECONDS
            sub.expires_at = now
            db.commit()
        self.request(c, "POST", "/api/demo-project", status=401)
        self.request(c, "DELETE", "/api/demo-project/" + item["instance_id"], status=401)
        with self.session() as db:
            self.assertEqual(len(self.rows(db.connection(), item["id"])["projects"]), 1)
        self.compare_source()

    def test_frozen_snapshot_tamper_rejected(self):
        payload = deepcopy(self.payload)
        row = payload["tables"]["project_schedule_baselines"][0]
        original = json.loads(row["snapshot"])
        original["activities"][0]["scope"] = "0"*64
        row["snapshot"] = json.dumps(original)
        row["digest"] = self.digest(original)
        path = self.folder / "bad-scope.json"
        path.write_text(json.dumps({"payload": payload, "sha256": self.digest(payload)}))
        with self.assertRaises(ValueError):
            self.read_template(path)
        self.compare_source()


if __name__ == "__main__":
    unittest.main(verbosity=2)
