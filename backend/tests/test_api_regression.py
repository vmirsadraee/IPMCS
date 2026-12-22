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
        expected = {
            **before, "schedule_reference_date": "2026-12-18",
            "tasks": [{
                **before["tasks"][0],
                "planned_start_day_from_date": None,
                "planned_finish_day_from_date": 1,
            }],
        }
        self.assertEqual(self.request("GET", url + "/wbs"), expected)
        with self.SessionLocal() as db:
            self.assertEqual(db.get(self.Project, pid).start_date, date(2026, 12, 18))
            row = db.get(self.Task, task["id"])
            self.assertEqual((row.planned_start_day, row.planned_finish_day), (0, 2))
            self.assertEqual(row.actual_start, "2026-12-17")
            self.assertEqual(row.planned_finish, "2026-12-20")
        project = self.request("PUT", url, {**payload, "start_date": None})
        self.assertIsNone(project["start_date"])
        expected["schedule_reference_date"] = None
        expected["tasks"][0]["planned_finish_day_from_date"] = None
        self.assertEqual(self.request("GET", url + "/wbs"), expected)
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

    def test_schedule_projection(self):
        # The WBS endpoint is the only schedule data source. Its existing
        # hierarchy and date values must remain intact.
        pid = self.request("POST", "/api/projects", {
            "code": "SCHED", "name": "Schedule", "start_date": "2026-12-17",
        })["id"]
        url = f"/api/projects/{pid}/wbs"
        self.assertEqual(self.request("GET", url)["tasks"], [])
        parent = self.task(pid, "P", progress_type="weighted")
        child = self.task(
            pid, "C", parent_task_id=parent["id"], weight=100, progress=25,
            planned_start="2026-12-17", duration=3,
            actual_start="2026-12-17", actual_finish="2026-12-20",
        )
        friday = self.task(pid, "FRI", planned_start="2026-12-18", duration=1)
        early = self.task(pid, "EARLY", planned_start="2026-12-16", planned_finish="2026-12-18")
        stored = self.task(pid, "STORED", duration=2)
        other_pid = self.project("OTHER-SCHED")["id"]
        other = self.task(other_pid, "OTHER", planned_start="2026-12-17", duration=1)
        with self.SessionLocal() as db:
            row = db.get(self.Task, child["id"])
            row.planned_start_day = 1  # Deliberate disagreement with calendar day 0.
            row.planned_finish_day = 2
            row = db.get(self.Task, stored["id"])
            row.planned_start_day = 0
            row.planned_finish_day = 1
            db.commit()

        def snapshot():
            with self.SessionLocal() as db:
                return [
                    tuple(getattr(task, column.name) for column in self.Task.__table__.columns)
                    for task in db.query(self.Task).order_by(self.Task.id).all()
                ]

        before = snapshot()
        tree = self.request("GET", url)
        self.assertEqual(tree["schedule_reference_date"], "2026-12-17")
        roots = tree["tasks"]
        self.assertEqual([task["id"] for task in roots], [
            parent["id"], friday["id"], early["id"], stored["id"],
        ])
        self.assertEqual(roots[0]["progress"], 25)
        # Summary dates are now derived, not stored; the leaf's raw offset remains unchanged.
        self.assertEqual(roots[0]["duration"], 3)
        self.assertEqual(roots[0]["planned_start"], "2026-12-17")
        self.assertEqual(roots[0]["planned_finish"], "2026-12-20")
        self.assertEqual(roots[0]["planned_start_day_from_date"], 0)
        self.assertIsNone(roots[0]["planned_start_day"])
        self.assertEqual(roots[0]["actual_finish"], "2026-12-20")
        self.assertEqual(len(roots[0]["children"]), 1)
        leaf = roots[0]["children"][0]
        self.assertEqual(leaf["id"], child["id"])
        self.assertEqual(leaf["duration"], 3)
        self.assertEqual(leaf["planned_start"], "2026-12-17")
        self.assertEqual(leaf["planned_finish"], "2026-12-20")
        self.assertEqual(leaf["actual_start"], "2026-12-17")
        self.assertEqual(leaf["actual_finish"], "2026-12-20")
        self.assertEqual(
            (leaf["planned_start_day"], leaf["planned_start_day_from_date"],
             leaf["planned_finish_day"], leaf["planned_finish_day_from_date"]),
            (1, 0, 2, 2),
        )
        self.assertIsNone(roots[1]["planned_start_day"])
        self.assertIsNone(roots[1]["planned_start_day_from_date"])
        self.assertEqual(roots[1]["planned_finish_day_from_date"], 1)
        self.assertIsNone(roots[2]["planned_start_day_from_date"])
        self.assertIsNone(roots[2]["planned_finish_day_from_date"])
        self.assertEqual(roots[3]["planned_start_day"], 0)
        self.assertEqual(roots[3]["planned_finish_day"], 1)
        self.assertIsNone(roots[3]["planned_start"])
        self.assertIsNone(roots[3]["planned_start_day_from_date"])
        missing = self.request("GET", f"/api/projects/{other_pid}/wbs")
        self.assertIsNone(missing["schedule_reference_date"])
        self.assertEqual(missing["tasks"][0]["id"], other["id"])
        self.assertIsNone(missing["tasks"][0]["planned_start_day_from_date"])
        self.assertEqual(self.request("GET", url), tree)
        self.assertEqual(snapshot(), before)  # No DB write on observation.
        self.request("GET", "/api/projects/999999999/wbs", status=404)

    def test_working_day_span(self):
        from datetime import date, timedelta
        from calendar_service import count_working_days, calculate_finish_date
        for weekday in range(7):
            start = date(2026, 12, 14) + timedelta(days=weekday)
            for week in [(0, 1, 2, 3, 5, 6), (0, 1, 2, 3, 4), (5,)]:
                for days in range(1, 26):
                    end = start + timedelta(days=days - 1)
                    expected = sum(
                        (start + timedelta(days=offset)).weekday() in week
                        for offset in range(days)
                    )
                    self.assertEqual(count_working_days(start, end, week), expected)
                for duration in (1, 2, 6, 7, 23):
                    end = calculate_finish_date(start, duration, week)
                    self.assertEqual(count_working_days(start, end, week), duration)
        self.assertEqual(count_working_days(date(2026, 12, 18), date(2026, 12, 18)), 0)
        self.assertEqual(count_working_days(date.max, date.max), 0)
        with self.assertRaises(ValueError):
            count_working_days(date(2026, 12, 18), date(2026, 12, 17))
        with self.assertRaises(ValueError):
            count_working_days(date.max, date.max, ())

    def test_cell_schedule_rollup_and_legacy_safety(self):
        pid = self.request("POST", "/api/projects", {
            "code": "CELL-SCHEDULE", "name": "Cell schedule", "start_date": "2026-12-17",
        })["id"]
        root = self.task(pid, "HOUSE", planned_start="2026-12-01", duration=3)
        foundation = self.task(pid, "FOUNDATION", parent_task_id=root["id"], weight=20)
        lean = self.task(pid, "LEAN", parent_task_id=foundation["id"], weight=40,
                         planned_start="2026-12-17", duration=3,
                         actual_start="2026-12-20", actual_finish="2026-12-21")
        rebar = self.task(pid, "REBAR", parent_task_id=foundation["id"], weight=40,
                          planned_start="2026-12-19", duration=3,
                          actual_start="2026-12-19")
        skeleton = self.task(pid, "SKELETON", parent_task_id=root["id"], weight=0,
                             include_in_progress=False,
                             planned_start="2026-12-24", duration=2)
        url = f"/api/projects/{pid}/wbs"
        task_url = lambda task: f"/api/tasks/{task['id']}"
        with self.SessionLocal() as db:
            row = db.get(self.Task, root["id"])
            row.planned_start_day = 1
            row.planned_finish_day = 3
            row.actual_start = "2026-12-01"
            row.actual_finish = "2026-12-05"
            db.commit()

        def raw_snapshot():
            with self.SessionLocal() as db:
                return [tuple(getattr(row, col.name) for col in self.Task.__table__.columns)
                        for row in db.query(self.Task).filter_by(project_id=pid).order_by(self.Task.id)]

        before = raw_snapshot()
        tree = self.request("GET", url)["tasks"][0]
        self.assertEqual((tree["planned_start"], tree["planned_finish"], tree["duration"]),
                         ("2026-12-17", "2026-12-26", 8))
        summary = tree["children"][0]
        self.assertEqual((summary["planned_start"], summary["planned_finish"], summary["duration"]),
                         ("2026-12-17", "2026-12-21", 4))  # Overlap: not 3 + 3.
        self.assertEqual(tree["planned_schedule_status"], "complete")
        self.assertEqual(tree["planned_start_day_from_date"], 0)
        self.assertEqual(tree["planned_finish_day_from_date"], 7)
        self.assertIsNone(tree["planned_start_day"])
        self.assertIsNone(tree["planned_finish_day"])
        self.assertIsNone(tree["progress"])  # Weights do not affect the schedule.
        self.assertEqual(tree["actual_start"], "2026-12-19")
        self.assertIsNone(tree["actual_finish"])
        self.assertEqual(tree["actual_schedule_status"], "in_progress")
        old = tree["stored_schedule"]
        self.assertEqual((old["planned_start"], old["duration"], old["planned_start_day"]),
                         ("2026-12-01", 3, 1))
        self.assertEqual(old["actual_finish"], "2026-12-05")
        rows = {row["id"]: row for row in self.request("GET", "/api/tasks")}
        self.assertEqual(rows[root["id"]]["duration"], tree["duration"])
        self.assertEqual(rows[root["id"]]["stored_schedule"], old)
        self.assertEqual(raw_snapshot(), before)

        for field in ("duration", "planned_start", "planned_finish", "actual_start", "actual_finish"):
            self.request("PUT", task_url(root), {field: None}, 409)
        self.assertEqual(raw_snapshot(), before)
        renamed = self.request("PUT", task_url(root), {"name": "Building renamed"})
        self.assertEqual(renamed["stored_schedule"], old)
        self.assertEqual(renamed["duration"], 8)

        self.request("PUT", task_url(rebar), {"actual_finish": "2026-12-23"})
        tree = self.request("GET", url)["tasks"][0]
        self.assertIsNone(tree["actual_finish"])
        self.assertEqual(tree["children"][0]["actual_finish"], "2026-12-23")
        self.request("PUT", task_url(skeleton),
                     {"actual_start": "2026-12-24", "actual_finish": "2026-12-26"})
        tree = self.request("GET", url)["tasks"][0]
        self.assertEqual(tree["actual_finish"], "2026-12-26")
        self.assertEqual(tree["actual_schedule_status"], "complete")
        self.request("PUT", task_url(skeleton), {"actual_start": None})
        tree = self.request("GET", url)["tasks"][0]
        self.assertIsNone(tree["actual_finish"])
        self.assertEqual(tree["actual_schedule_status"], "incomplete")
        self.request("PUT", task_url(skeleton), {"actual_start": "2026-12-27"})
        tree = self.request("GET", url)["tasks"][0]
        self.assertIsNone(tree["actual_finish"])
        self.assertIsNone(tree["actual_start"])
        self.assertEqual(tree["actual_schedule_status"], "invalid")
        self.request("PUT", task_url(skeleton), {"actual_start": "2026-12-24"})
        self.assertEqual(self.request("GET", url)["tasks"][0]["actual_finish"], "2026-12-26")

        # A partial plan propagates missing endpoints, never invents them
        # from a prior summary or the stored relative offsets.
        self.request("PUT", task_url(rebar), {"planned_start": None})
        tree = self.request("GET", url)["tasks"][0]
        self.assertIsNone(tree["planned_start"])
        self.assertEqual(tree["planned_finish"], "2026-12-26")
        self.assertIsNone(tree["duration"])
        self.assertEqual(tree["planned_schedule_status"], "incomplete")
        self.request("PUT", task_url(rebar), {"planned_start": "2026-12-19"})
        self.assertEqual(self.request("GET", url)["tasks"][0]["duration"], 8)

        # Detect a legacy reversed date, malformed date and duration mismatch,
        # without erroring on the whole project or overwriting records.
        for change in (
            {"planned_finish": "2026-12-16"},
            {"planned_finish": "bad-date"},
            {"planned_finish": "2026-12-22"},
        ):
            with self.SessionLocal() as db:
                row = db.get(self.Task, lean["id"])
                for key, value in change.items():
                    setattr(row, key, value)
                db.commit()
            before = raw_snapshot()
            tree = self.request("GET", url)["tasks"][0]
            self.assertEqual(tree["planned_schedule_status"], "invalid")
            self.assertIsNone(tree["duration"])
            rows = {row["id"]: row for row in self.request("GET", "/api/tasks")}
            self.assertEqual(rows[lean["id"]]["planned_schedule_status"], "invalid")
            self.assertEqual(raw_snapshot(), before)
        with self.SessionLocal() as db:
            row = db.get(self.Task, lean["id"])
            row.planned_finish = "2026-12-20"
            db.commit()
        self.assertEqual(self.request("GET", url)["tasks"][0]["duration"], 8)

        # Moving the last child must not reactivate an old stored plan.
        legacy = self.task(pid, "OLD-PLAN", planned_start="2026-12-16", duration=2)
        movable = self.task(pid, "MOVABLE", parent_task_id=legacy["id"])
        self.request("PUT", task_url(movable), {"parent_task_id": None}, 409)
        untouched = self.task(pid, "UNTOUCHED")
        self.request("PUT", task_url(movable), {"parent_task_id": untouched["id"]}, 409)
        movable2 = self.task(pid, "MOVABLE2", parent_task_id=untouched["id"],
                             planned_start="2026-12-17", duration=1)
        self.request("PUT", task_url(movable2), {"parent_task_id": None})
        rows = {row["id"]: row for row in self.request("GET", "/api/tasks")}
        self.assertEqual(rows[untouched["id"]]["cell_type"], "leaf")
        self.assertIsNone(rows[untouched["id"]]["duration"])

    def test_multilevel_cell_progress_and_draft_weights(self):
        pid = self.project("CELLS")["id"]
        root = self.task(pid, "HOUSE", weight=100)
        shell = self.task(pid, "SHELL", parent_task_id=root["id"], weight=60)
        fin = self.task(pid, "FIN", parent_task_id=root["id"], weight=40, progress=20)
        foundation = self.task(pid, "FOUNDATION", parent_task_id=shell["id"], weight=30)
        skeleton = self.task(pid, "SKELETON", parent_task_id=shell["id"], weight=70, progress=50)
        first = self.task(pid, "COMPACT", parent_task_id=foundation["id"], weight=10, progress=100)
        root_url = f"/api/projects/{pid}"
        tree = self.request("GET", root_url + "/wbs")["tasks"][0]
        self.assertIsNone(tree["progress"])
        self.assertEqual(tree["progress_status"], "child_unavailable")
        draft = tree["children"][0]["children"][0]
        self.assertEqual(draft["child_weight_total"], 10)
        self.assertEqual(draft["progress_status"], "weights_incomplete")
        self.assertIsNone(draft["progress"])
        self.assertIsNone(self.request("GET", root_url + "/progress")["progress"])
        for code, weight, progress in [
            ("LEAN", 10, 100), ("REBAR", 35, 60), ("FORM", 15, 40), ("POUR", 30, 0)
        ]:
            self.task(pid, code, parent_task_id=foundation["id"], weight=weight, progress=progress)
        for task, expected in [(foundation, 47), (shell, 49.1), (root, 37.46)]:
            url = f"/api/tasks/{task['id']}"
            value = self.request("GET", url + "/progress")
            self.assertEqual(value["progress"], expected)
            self.assertEqual(value["cell_type"], "composite")
            self.assertEqual(value["progress_type"], "weighted")
            weighted = self.request("GET", url + "/weighted-progress")
            self.assertEqual(weighted["progress"], expected)
            self.assertEqual(weighted["progress_status"], "valid")
            self.assertEqual(self.request("GET", url + "/validate-weights")["is_valid"], True)
        self.assertEqual(self.request("GET", root_url + "/progress")["progress"], 37.46)
        rows = {task["id"]: task for task in self.request("GET", "/api/tasks")}
        self.assertEqual(rows[foundation["id"]]["stored_progress_type"], "manual")
        self.assertEqual(rows[foundation["id"]]["progress"], 47)
        self.assertEqual(rows[first["id"]]["cell_type"], "leaf")
        # A summary can still be renamed and edited without replacing its method.
        url = f"/api/tasks/{foundation['id']}"
        changed = self.request("PUT", url, {"name": "Foundation renamed", "progress_type": "weighted"})
        self.assertEqual(changed["stored_progress_type"], "manual")
        self.assertEqual(changed["progress"], 47)
        for bad in [{"progress": 90}, {"progress_type": "manual"}, {"progress_type": "quantity"}]:
            self.request("PUT", url, bad, 409)
        self.assertEqual(self.request("GET", url + "/progress-history"), [])
        self.request("PUT", f"/api/tasks/{first['id']}", {"weight": 20})
        self.assertIsNone(self.request("GET", url + "/progress")["progress"])
        self.assertEqual(self.request("GET", url + "/validate-weights")["total_weight"], 110)
        self.request("PUT", f"/api/tasks/{first['id']}", {"weight": 10})
        self.assertEqual(self.request("GET", url + "/progress")["progress"], 47)
        # Excluded descendants and zero-weight cells do not contribute.
        placeholder = self.task(
            pid, "EMPTY-WEIGHTED", parent_task_id=foundation["id"],
            progress_type="weighted", weight=0,
        )
        self.assertEqual(placeholder["progress_status"], "awaiting_children")
        self.assertEqual(self.request("GET", url + "/progress")["progress"], 47)
        self.request("PUT", f"/api/tasks/{first['id']}", {"include_in_progress": False})
        self.assertIsNone(self.request("GET", url + "/progress")["progress"])
        self.request("PUT", f"/api/tasks/{first['id']}", {"include_in_progress": True})
        self.assertEqual(self.request("GET", url + "/progress")["progress"], 47)
        # Root weights may be drafted; the page remains loadable.
        self.request("PUT", f"/api/tasks/{root['id']}", {"weight": 80})
        self.assertEqual(self.request("GET", root_url + "/progress")["progress_status"], "weights_incomplete")
        self.request("GET", root_url + "/wbs")

    def test_cell_transitions_and_legacy_execution_preservation(self):
        pid = self.project("TRANSITIONS")["id"]
        executed = self.task(pid, "EXECUTED", progress=35, weight=25)
        quantity_cell = self.task(pid, "QUANTITY-CELL", progress_type="quantity", weight=25)
        qid = self.request("POST", "/api/task-quantities", {
            "task_id": quantity_cell["id"], "unit": "m3",
            "original_quantity": 100, "planned_quantity": 100, "actual_quantity": 20,
        })["id"]
        report = self.request("POST", f"/api/tasks/{quantity_cell['id']}/execution-reports", {
            "task_id": quantity_cell["id"], "report_date": "2026-12-17", "period_quantity": 10,
        }, 201)
        fresh = self.task(pid, "FRESH", weight=25)
        other = self.task(pid, "OTHER", weight=25)
        child = self.task(pid, "CHILD", parent_task_id=fresh["id"], weight=100)
        for parent in (executed, quantity_cell):
            self.request("POST", "/api/tasks", {
                "project_id": pid, "parent_task_id": parent["id"], "code": "BLOCKED", "name": "Blocked",
            }, 409)
            self.request("PUT", f"/api/tasks/{child['id']}", {"parent_task_id": parent["id"]}, 409)
        self.request("PUT", f"/api/tasks/{executed['id']}", {"progress_type": "weighted"}, 409)
        self.request("PUT", f"/api/tasks/{quantity_cell['id']}", {"progress": 95}, 409)
        # Moving the only child from an untouched cell is safe.
        self.request("PUT", f"/api/tasks/{child['id']}", {"parent_task_id": other["id"]})
        rows = {task["id"]: task for task in self.request("GET", "/api/tasks")}
        self.assertEqual(rows[fresh["id"]]["cell_type"], "leaf")
        self.assertEqual(rows[other["id"]]["cell_type"], "composite")

        # Simulate previously allowed legacy parent data without erasing any of it.
        with self.SessionLocal() as db:
            row = db.get(self.Task, child["id"])
            row.parent_task_id = quantity_cell["id"]
            row.progress = 40
            db.commit()
        qurl = f"/api/tasks/{quantity_cell['id']}"
        progress = self.request("GET", qurl + "/progress")
        self.assertEqual(progress["progress"], 40)
        self.assertEqual(progress["progress_type"], "weighted")
        self.assertIsNone(progress["planned_quantity"])
        self.assertEqual(self.request("GET", qurl + "/execution-summary?as_of_date=2026-12-17")["quantity_progress"], 30)
        self.assertTrue(self.request("GET", qurl + "/execution-summary")["historical_only"])
        self.assertEqual(self.request("GET", qurl + "/execution-reports")[0]["id"], report["id"])
        self.request("POST", "/api/task-quantities", {
            "task_id": quantity_cell["id"], "unit": "m3", "original_quantity": 100,
            "planned_quantity": 100, "actual_quantity": 0,
        }, 409)
        self.request("PUT", f"/api/task-quantities/{qid}", {"actual_quantity": 99}, 409)
        self.request("POST", qurl + "/execution-reports", {
            "task_id": quantity_cell["id"], "report_date": "2026-12-18", "period_quantity": 5,
        }, 409)
        self.request("PUT", f"/api/execution-reports/{report['id']}", {
            "period_quantity": 99, "reason": "Blocked correction",
        }, 409)
        self.request("PUT", f"/api/tasks/{child['id']}", {"parent_task_id": fresh["id"]}, 409)
        rows = {task["id"]: task for task in self.request("GET", "/api/tasks")}
        self.assertEqual(rows[quantity_cell["id"]]["stored_progress_type"], "quantity")
        self.assertEqual(rows[quantity_cell["id"]]["progress"], 40)
        quantities = self.request("GET", "/api/task-quantities")
        self.assertEqual(next(row for row in quantities if row["id"] == qid)["actual_quantity"], 30)
        self.assertEqual(self.request("GET", qurl + "/execution-reports")[0]["period_quantity"], 10)
        # A legacy manual composite no longer counts its stored manual progress.
        with self.SessionLocal() as db:
            db.get(self.Task, child["id"]).parent_task_id = executed["id"]
            db.commit()
        legacy = self.request("GET", f"/api/tasks/{executed['id']}/progress")
        self.assertEqual(legacy["progress"], 40)
        rows = {task["id"]: task for task in self.request("GET", "/api/tasks")}
        self.assertEqual(rows[executed["id"]]["stored_progress"], 35)
        self.request("PUT", f"/api/tasks/{child['id']}", {"parent_task_id": None}, 409)

    def test_cell_snapshot_query_scaling(self):
        from sqlalchemy import event
        pid = self.project("CELL-SCALE")["id"]
        with self.SessionLocal() as db:
            parent = self.Task(project_id=pid, code="P", name="Root", weight=100)
            db.add(parent)
            db.flush()
            for group in range(10):
                group_task = self.Task(
                    project_id=pid, parent_task_id=parent.id, code=f"G{group}",
                    name=f"Group {group}", weight=10,
                )
                db.add(group_task)
                db.flush()
                db.add_all([
                    self.Task(
                        project_id=pid, parent_task_id=group_task.id,
                        code=f"{group}-{i}", name=f"Cell {i}", weight=1, progress=50,
                        duration=3, planned_start="2026-12-17", planned_finish="2026-12-20",
                    )
                    for i in range(100)
                ])
            db.commit()
            engine = db.get_bind()
        selects = []
        def count_select(conn, cursor, statement, params, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                selects.append(statement)
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            tree = self.request("GET", f"/api/projects/{pid}/wbs")["tasks"][0]
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        self.assertEqual(tree["progress"], 50)
        self.assertEqual(tree["duration"], 3)
        self.assertEqual(tree["planned_schedule_status"], "complete")
        self.assertEqual(len(tree["children"]), 10)
        self.assertEqual(sum(len(row["children"]) for row in tree["children"]), 1000)
        self.assertLessEqual(len(selects), 4, f"Unexpected per-cell DB queries: {len(selects)}")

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
