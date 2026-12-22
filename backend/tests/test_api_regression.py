"""Run from any directory: python backend/tests/test_api_regression.py

Requires the application's dependencies and the FastAPI TestClient transport.
The test process uses a fresh temporary SQLite database, never the project DB.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path


class APIRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend = Path(__file__).resolve().parents[1]
        # Refuse to test against an already initialized production connection.
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run these tests in a fresh Python process.")
        sys.path.insert(0, str(backend))
        cls.addClassCleanup(sys.path.remove, str(backend))

        original_cwd = Path.cwd()
        temporary = tempfile.TemporaryDirectory(prefix="ipmcs_api_test_")
        cls.addClassCleanup(temporary.cleanup)
        os.chdir(temporary.name)
        cls.addClassCleanup(os.chdir, original_cwd)

        from database import engine, SessionLocal

        cls.addClassCleanup(engine.dispose)
        test_db = Path(engine.url.database).resolve()
        if (
            test_db.parent != Path(temporary.name).resolve()
            or test_db == (backend / "ipmcs.db").resolve()
        ):
            raise RuntimeError("Database isolation failed.")

        from main import app
        from models import Project, Task
        from fastapi.testclient import TestClient

        cls.SessionLocal = SessionLocal
        cls.Project = Project
        cls.Task = Task
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.addClassCleanup(cls.client.__exit__, None, None, None)

    def request(self, method, path, data=None, status=200):
        kwargs = {"json": data} if data is not None else {}
        response = self.client.request(method, path, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def project(self, code):
        return self.request("POST", "/api/projects", {"code": code, "name": code})

    def task(self, project_id, code, **fields):
        return self.request("POST", "/api/tasks", {
            "project_id": project_id, "code": code, "name": code, **fields,
        })

    def test_calendar(self):
        project = self.project("CAL")
        task = self.task(project["id"], "T01", planned_start="2026-12-17", duration=3)
        self.assertEqual(task["planned_finish"], "2026-12-20")
        url = f"/api/tasks/{task['id']}"
        steps = [
            ({"duration": 5}, "2026-12-22"),
            ({"planned_start": "2026-12-19"}, "2026-12-23"),
            ({"planned_start": "2026-12-18", "duration": 1}, "2026-12-19"),
            ({"planned_finish": "2026-12-30"}, "2026-12-19"),
            ({"progress": 20}, "2026-12-19"),
            ({"duration": None}, "2026-12-19"),
            ({"planned_finish": "2026-12-25"}, "2026-12-25"),
        ]
        for payload, finish in steps:
            with self.subTest(payload=payload):
                task = self.request("PUT", url, payload)
                self.assertEqual(task["planned_finish"], finish)
                if "duration" in payload:
                    self.assertEqual(task["duration"], payload["duration"])
        self.request("PUT", url, {"duration": 0}, 422)
        setup = {
            "project": {"code": "SETUP", "name": "Setup"},
            "main_operations": [{
                "code": "OP01", "name": "Operation", "weight": 100,
                "planned_start": "2026-12-17", "duration": 3,
            }],
        }
        project = self.request("POST", "/api/projects/setup", setup)
        with self.SessionLocal() as db:
            operation = db.query(self.Task).filter_by(project_id=project["id"]).one()
            self.assertEqual(operation.planned_finish, "2026-12-20")
        setup["project"]["code"] = "ROLLBACK"
        setup["main_operations"][0]["planned_start"] = "9999-12-31"
        self.request("POST", "/api/projects/setup", setup, 422)
        with self.SessionLocal() as db:
            self.assertEqual(db.query(self.Project).filter_by(code="ROLLBACK").count(), 0)

    def test_project_calendar_reference(self):
        from datetime import date

        self.assertIsNone(self.project("NO-ANCHOR")["start_date"])
        payload = {"code": "ANCHOR", "name": "Calendar reference"}
        project = self.request("POST", "/api/projects", {
            **payload, "start_date": "2026-12-17",
        })
        pid = project["id"]
        url = f"/api/projects/{pid}"
        self.assertEqual(project["start_date"], "2026-12-17")
        task = self.task(
            pid, "T01", planned_start="2026-12-17", duration=3,
            actual_start="2026-12-17",
        )
        with self.SessionLocal() as db:
            row = db.get(self.Task, task["id"])
            row.planned_start_day = 0
            row.planned_finish_day = 2
            db.commit()
        before = self.request("GET", url + "/wbs")
        # Old clients omit start_date. Explicit null clears it instead.
        project = self.request("PUT", url, payload)
        self.assertEqual(project["start_date"], "2026-12-17")
        project = self.request("PUT", url, {
            **payload, "start_date": "2026-12-18",
        })
        self.assertEqual(project["start_date"], "2026-12-18")
        self.request("PUT", url, {**payload, "start_date": "2026-02-30"}, 422)
        persisted = next(
            row for row in self.request("GET", "/api/projects")
            if row["id"] == pid
        )
        self.assertEqual(persisted["start_date"], "2026-12-18")
        self.assertEqual(self.request("GET", url + "/wbs"), before)
        with self.SessionLocal() as db:
            self.assertEqual(db.get(self.Project, pid).start_date, date(2026, 12, 18))
            row = db.get(self.Task, task["id"])
            self.assertEqual((row.planned_start_day, row.planned_finish_day), (0, 2))
            self.assertEqual(row.actual_start, "2026-12-17")
            self.assertEqual(row.planned_finish, "2026-12-20")
        project = self.request("PUT", url, {**payload, "start_date": None})
        self.assertIsNone(project["start_date"])
        self.assertEqual(self.request("GET", url + "/wbs"), before)
        for code, start in [("SETUP-ANCHOR", "2026-12-19"), ("SETUP-NO-ANCHOR", None)]:
            project = self.request("POST", "/api/projects/setup", {
                "project": {"code": code, "name": code, "start_date": start},
                "main_operations": [{"code": "OP01", "name": "Operation", "weight": 100}],
            })
            self.assertEqual(project["start_date"], start)
            with self.SessionLocal() as db:
                self.assertEqual(
                    db.get(self.Project, project["id"]).start_date,
                    date.fromisoformat(start) if start else None,
                )

    def test_relative_working_day_conversions(self):
        from datetime import date, timedelta
        from calendar_service import (
            DEFAULT_WORKING_WEEKDAYS, calculate_finish_date,
            date_from_working_day_offset, working_day_offset_from_date,
        )

        start = date(2026, 12, 17)  # Thursday
        for offset, expected in [(0, 17), (1, 19), (2, 20), (6, 24)]:
            self.assertEqual(
                date_from_working_day_offset(start, offset), date(2026, 12, expected)
            )
        self.assertEqual(
            date_from_working_day_offset(start + timedelta(days=1), 0),
            date(2026, 12, 19),
        )
        for days in (DEFAULT_WORKING_WEEKDAYS, (0, 2), tuple(range(7))):
            for shift in range(7):
                anchor = start + timedelta(days=shift)
                for offset in (0, 1, 2, 6, 7, 42, 365):
                    with self.subTest(days=days, shift=shift, offset=offset):
                        result = date_from_working_day_offset(anchor, offset, days)
                        self.assertEqual(result, calculate_finish_date(anchor, offset + 1, days))
                        self.assertEqual(working_day_offset_from_date(anchor, result, days), offset)
        for invalid in (-1, 2.5, True):
            with self.assertRaises(ValueError):
                date_from_working_day_offset(start, invalid)
        for invalid in (date(2026, 12, 16), date(2026, 12, 18)):
            with self.assertRaises(ValueError):
                working_day_offset_from_date(start, invalid)
        with self.assertRaises(ValueError):
            date_from_working_day_offset(start, 0, ())
        with self.assertRaises(OverflowError):
            date_from_working_day_offset(date.max, 1)

    def test_projects_wbs_and_progress(self):
        self.assertEqual(self.request("GET", "/api/health")["status"], "healthy")
        self.assertEqual(self.request("GET", "/")["status"], "ok")
        project = self.project("WBS")
        pid = project["id"]
        self.request("GET", "/api/dashboard/summary")
        self.assertIn(pid, [p["id"] for p in self.request("GET", "/api/projects")])
        project = self.request("PUT", f"/api/projects/{pid}", {
            "code": "WBS", "name": "Updated project",
        })
        self.assertEqual(project["name"], "Updated project")
        self.request("POST", "/api/projects", {"code": "WBS", "name": "Duplicate"}, 409)
        parent = self.task(pid, "P", progress_type="weighted")
        child = self.task(pid, "C", parent_task_id=parent["id"], weight=100)
        url = f"/api/tasks/{child['id']}"
        self.request("PUT", url, {"progress": 40, "actual_start": "2026-12-17"})
        self.assertEqual(self.request("GET", url + "/progress-history")[-1]["recorded_progress"], 40)
        self.assertIn(child["id"], [t["id"] for t in self.request("GET", "/api/tasks")])
        parent_url = f"/api/tasks/{parent['id']}"
        self.assertTrue(self.request("GET", parent_url + "/validate-weights")["is_valid"])
        self.assertEqual(self.request("GET", parent_url + "/weighted-progress")["progress"], 40)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/progress")["progress"], 40)
        tree = self.request("GET", f"/api/projects/{pid}/wbs")["tasks"]
        self.assertEqual(tree[0]["children"][0]["actual_start"], "2026-12-17")
        self.request("PUT", parent_url, {"parent_task_id": child["id"]}, 400)
        self.request("DELETE", f"/api/projects/{pid}")
        self.assertNotIn(pid, [p["id"] for p in self.request("GET", "/api/projects")])

    def test_readiness_dependencies_and_constraints(self):
        pid = self.project("READY")["id"]
        predecessor = self.task(pid, "PRE", weight=50)["id"]
        successor = self.task(pid, "SUC", weight=50)["id"]
        url = f"/api/tasks/{successor}"
        dependency = {
            "predecessor_task_id": predecessor,
            "successor_task_id": successor,
            "dependency_type": "FS",
        }
        dep = self.request("POST", "/api/task-dependencies", dependency)
        self.assertEqual(self.request("GET", url + "/readiness")["readiness"], "blocked")
        self.request("POST", "/api/task-dependencies", dependency, 409)
        self.request("POST", "/api/task-dependencies", {
            "predecessor_task_id": successor, "successor_task_id": predecessor,
        }, 400)
        self.assertEqual(len(self.request("GET", url + "/dependencies")), 1)
        self.request("PUT", f"/api/tasks/{predecessor}", {"status": "completed", "progress": 100})
        self.assertEqual(self.request("GET", url + "/readiness")["readiness"], "ready")
        constraint = self.request("POST", url + "/execution-constraints", {
            "constraint_type": "materials", "description": "Waiting for concrete",
        }, 201)
        self.assertEqual(self.request("GET", url + "/readiness")["readiness"], "blocked")
        self.assertEqual(len(self.request("GET", url + "/execution-constraints")), 1)
        self.request("PUT", f"/api/execution-constraints/{constraint['id']}", {"status": "resolved"})
        self.assertEqual(self.request("GET", url + "/readiness")["readiness"], "ready")
        self.request("DELETE", f"/api/task-dependencies/{dep['id']}")
        self.assertEqual(self.request("GET", url + "/dependencies"), [])

    def test_quantities_and_execution_reports(self):
        pid = self.project("QUANTITY")["id"]
        tid = self.task(pid, "Q", progress_type="quantity")["id"]
        url = f"/api/tasks/{tid}"
        quantity = self.request("POST", "/api/task-quantities", {
            "task_id": tid, "unit": "m3", "original_quantity": 100,
            "planned_quantity": 100, "actual_quantity": 10,
        })
        qurl = f"/api/task-quantities/{quantity['id']}"
        self.request("PUT", qurl, {"actual_quantity": 20})
        self.assertEqual(self.request("GET", qurl + "/history")[-1]["recorded_quantity"], 20)
        self.assertEqual(self.request("GET", url + "/progress")["progress"], 20)
        self.assertTrue(self.request("GET", "/api/task-quantities"))
        payload = {"task_id": tid, "report_date": "2026-12-17", "period_quantity": 15}
        report = self.request("POST", url + "/execution-reports", payload, 201)
        self.request("POST", url + "/execution-reports", payload, 409)
        self.assertEqual(len(self.request("GET", url + "/execution-reports")), 1)
        rurl = f"/api/execution-reports/{report['id']}"
        self.request("PUT", rurl, {"period_quantity": 25, "reason": "Measured correction"})
        self.assertEqual(self.request("GET", rurl + "/history")[-1]["recorded_quantity"], 25)
        summary = self.request("GET", url + "/execution-summary?as_of_date=2026-12-17")
        self.assertEqual(summary["opening_quantity"], 20)
        self.assertEqual(summary["cumulative_quantity"], 45)
        self.assertEqual(summary["quantity_progress"], 45)
        self.assertEqual(self.request("GET", url + "/progress")["progress"], 45)


if __name__ == "__main__":
    unittest.main(verbosity=2)
