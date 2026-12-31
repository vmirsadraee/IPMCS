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
        os.environ["IPMCS_DB_PATH"] = str(Path(temporary.name) / "ipmcs.db")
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
        from auth_routes import create_account
        create_account("regression-admin", "Regression administrator", "temporary-test-password", role="administrator")
        login = cls.client.post("/api/auth/login", json={"username":"regression-admin", "password":"temporary-test-password"})
        if login.status_code != 200:
            raise RuntimeError(f"Regression login failed: {login.status_code}")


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

    def test_management_report_excel_consistency_and_scope(self):
        from datetime import datetime, timezone, timedelta
        from io import BytesIO
        from openpyxl import load_workbook
        from models import ProjectScheduleBaseline, ProjectCostBaseline
        from calendar_service import date_from_working_day_offset
        start = date_from_working_day_offset(
            datetime.now(timezone.utc).date() - timedelta(days=20), 0
        )
        pid = self.request("POST", "/api/projects", {
            "code": "REPORT", "name": "=1+1", "start_date": start.isoformat(),
        })["id"]
        root = self.task(pid, "ROOT", weight=100)
        a = self.request("POST", "/api/tasks", {
            "project_id": pid, "parent_task_id": root["id"], "code": "A",
            "name": "=2+2", "weight": 60, "planned_start": start.isoformat(),
            "duration": 3, "progress": 50,
        })
        b = self.task(pid, "B", parent_task_id=root["id"], weight=40,
                      planned_start=start.isoformat(), duration=3, progress=25)
        base = f"/api/projects/{pid}"
        endpoint = base + "/management-report"
        before = self.request("GET", endpoint)
        self.assertIsNone(before["baseline"])
        self.assertIsNone(before["budget"])
        self.assertEqual(before["progress"]["percent"], 40)
        self.assertIsNone(before["cost"]["currency"])
        blank = self.client.get(endpoint+"/excel",params={"expected_digest":before["digest"]})
        self.assertEqual(blank.status_code,200)
        empty_book=load_workbook(BytesIO(blank.content))
        self.assertEqual(empty_book.sheetnames,["Summary","Current WBS","Resources","Notes"])
        # Freeze the original complete schedule, and a partial resource budget.
        review = self.request("GET", base+"/schedule-baselines/preview")
        self.request("POST", base+"/schedule-baselines", {
            "source": "recorded", "title": "Original", "reason": "Test",
            "expected_digest": review["digest"], "expected_latest_version": 0,
        }, 201)
        res = base+"/resources"
        self.request("PUT", res+"/settings", {"currency": "IRR"})
        r = self.request("POST", res+"/catalog", {
            "code": "STEEL", "name": "میلگرد", "unit": "t", "category": "material",
        }, 201)
        pa = self.request("POST", res+"/plans", {
            "task_id": a["id"], "resource_id": r["id"], "quantity": "60", "rate": "340000000",
        }, 201)
        review = self.request("GET", base+"/cost-budgets/preview")
        self.request("POST", base+"/cost-budgets", {
            "title": "Approved", "reason": "Test", "expected_digest": review["digest"],
            "expected_latest_version": 0, "allow_partial": True,
        }, 201)
        self.request("PUT", res+f"/plans/{pa['id']}", {"quantity":"60","rate":"345000000"})
        self.request("POST", res+f"/plans/{pa['id']}/usage", {
            "usage_date": datetime.now(timezone.utc).date().isoformat(),
            "reference":"INV","quantity":"24","rate":"350000000",
        },201)
        report = self.request("GET", endpoint)
        self.assertEqual(report["baseline"]["version"], 1)
        self.assertTrue(report["budget"]["partial"])
        self.assertEqual(report["variance"]["summary"], self.request("GET",base+"/schedule-baselines/1/cellular-variance")["summary"])
        self.assertEqual(report["cost"]["planned_cost"], "20700000000.00")
        self.assertEqual(report["cost"]["actual_cost"], "8400000000.00")
        self.assertEqual(report["budget_comparison"]["summary"]["budget_cost"],"20400000000.00")
        self.assertEqual(report["budget_comparison"]["summary"]["plan_change"],"300000000.00")
        self.assertEqual(report["cost"]["assigned_leaf_count"],1)
        self.assertEqual(report["cost"]["leaf_count"],2)
        def captured():
            with self.SessionLocal() as db:
                return [(m.__name__, [tuple(getattr(row, col.name) for col in m.__table__.columns)
                        for row in db.query(m).filter_by(project_id=pid).order_by(m.id)])
                        for m in (self.Task, ProjectScheduleBaseline, ProjectCostBaseline)]
        persisted = captured()
        self.assertEqual(report, self.request("GET",endpoint))
        response = self.client.get(endpoint+"/excel",params={"expected_digest":report["digest"]})
        self.assertEqual(response.status_code,200,response.text[:300] if response.status_code != 200 else "")
        self.assertIn("spreadsheetml",response.headers["content-type"])
        self.assertEqual(response.headers["cache-control"],"no-store")
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames,["Summary","Current WBS","Resources","Frozen physical variance","Frozen budget scope","Notes"])
        self.assertEqual(book["Summary"]["B3"].value,"=1+1")
        self.assertEqual(book["Summary"]["B3"].data_type,"s")
        self.assertEqual(book["Current WBS"]["E3"].value,"=2+2")
        self.assertEqual(book["Current WBS"]["E3"].data_type,"s")
        self.assertEqual(book["Resources"]["B2"].value,"میلگرد")
        self.assertEqual(book["Resources"]["E2"].value,60)
        self.assertEqual(book["Current WBS"]["U3"].value,20700000000)
        self.assertEqual(book["Current WBS"]["V3"].value,8400000000)
        self.assertEqual(book["Frozen budget scope"]["E3"].value,20400000000)
        self.assertTrue(all(cell.data_type != "f" for sh in book for row in sh for cell in row))
        self.assertEqual(captured(),persisted)
        # Excel's precision limit is explicit, rather than a silent rounded cost.
        from report_routes import make_workbook
        report["cost"]["planned_cost"]="123456789012345678.99"
        exact=load_workbook(BytesIO(make_workbook(report)))
        values={r[0].value:r[4] for r in exact["Summary"].iter_rows(min_row=2)}
        self.assertEqual(values["Current recorded planned cost"].data_type,"s")
        self.assertEqual(values["Current recorded planned cost"].value,"123456789012345678.99")
        # Export is refused if the previously displayed snapshot is stale.
        self.request("PUT",f"/api/tasks/{a['id']}",{"progress":75})
        response=self.client.get(endpoint+"/excel",params={"expected_digest":report["digest"]})
        self.assertEqual(response.status_code,409)
        # Scope change invalidates physical comparisons but does not erase the frozen budget.
        self.task(pid,"NEW",parent_task_id=root["id"],weight=0)
        changed=self.request("GET",endpoint)
        self.assertIsNone(changed["variance"]["summary"]["actual_percent"])
        self.assertIsNone(changed["schedule"]["finish_slip_days"])
        self.assertEqual(changed["budget_comparison"]["summary"]["budget_cost"],"20400000000.00")

    def test_cost_budget_versions_and_reconciliation(self):
        from datetime import datetime, timezone
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        pid = self.project("BUDGET-VERSIONS")["id"]
        root = self.task(pid,"R",weight=100)
        sub = self.task(pid,"SUB",parent_task_id=root["id"],weight=100)
        a = self.task(pid,"A",parent_task_id=sub["id"],weight=100,progress=40)
        b = self.task(pid,"B",parent_task_id=sub["id"],weight=0,include_in_progress=False)
        url = f"/api/projects/{pid}/resources"
        budget = f"/api/projects/{pid}/cost-budgets"
        self.assertEqual(self.request("GET",budget+"/preview")["status"],"blocked")
        self.request("PUT",url+"/settings",{"currency":"IRR"})
        cat = {"code":"STEEL","name":"Steel","category":"material","unit":"t"}
        r = self.request("POST",url+"/catalog",cat,201)
        lab = self.request("POST",url+"/catalog",{"code":"LAB","name":"Labor","category":"labor","unit":"h"},201)
        def alloc(task,rid,q,rate):
            return self.request("POST",url+"/plans",{"task_id":task["id"],"resource_id":rid,
                "quantity":q,"rate":rate},201)["id"]
        pa = alloc(a,r["id"],"60","340000000")
        pb = alloc(b,lab["id"],"100","500000")
        def book(plan_id,ref,q,rate):
            return self.request("POST",url+f"/plans/{plan_id}/usage",{"usage_date":datetime.now(timezone.utc).date().isoformat(),
                "reference":ref,"quantity":q,"rate":rate},201)
        review = self.request("GET",budget+"/preview")
        self.assertFalse(review["snapshot"]["partial"])
        self.assertEqual(review["snapshot"]["budget_cost"],"20450000000.00")
        act=book(pa,"INV","24","350000000")
        # Actual booking/progress do not invalidate a budget review.
        self.request("PUT",f"/api/tasks/{a['id']}",{"progress":50})
        self.assertEqual(self.request("GET",budget+"/preview")["digest"],review["digest"])
        payload = {"title":"V1","reason":"Approved scope","expected_digest":review["digest"],"expected_latest_version":0}
        # Concurrent acceptance: exactly one version committed.
        barrier = Barrier(2)
        def accept():
            barrier.wait()
            return self.client.post(budget,json=payload).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(accept) for _ in range(2)]
            self.assertEqual(sorted(job.result() for job in jobs),[201,409])
        self.assertEqual(len(self.request("GET",budget)),1)
        self.request("POST",budget,{**payload,"expected_latest_version":1},409)
        self.request("PUT",url+f"/plans/{pa}",{"quantity":"70","rate":"330000000"})
        self.request("DELETE",url+f"/plans/{pb}")
        self.request("DELETE",url+f"/catalog/{lab['id']}",status=409)
        self.request("PUT",url+f"/catalog/{lab['id']}",{"code":"LAB","name":"Labor","category":"labor","unit":"day"},409)
        self.assertTrue(next(r for r in self.request("GET",url)["resources"] if r["id"]==lab["id"])["identity_locked"])
        # New resource at an existing cell is outside V1. New cell also outside.
        px=alloc(a,lab["id"],"10","50")
        book(px,"HOURS","2","60")
        c=self.task(pid,"C",weight=0,include_in_progress=False)
        pc=alloc(c,r["id"],"10","5")
        book(pc,"OTHER","1","5")
        # Move A to a new summary; accepted hierarchy retains original grouping.
        newroot=self.task(pid,"NEW",weight=0,include_in_progress=False)
        self.request("PUT",f"/api/tasks/{a['id']}",{"parent_task_id":newroot["id"]})
        v1=self.request("GET",budget+"/1")
        self.assertEqual(v1["snapshot"],review["snapshot"])
        comp=v1["comparison"]
        self.assertEqual(comp["summary"],{
            "budget_cost":"20450000000.00","matched_plan_cost":"23100000000.00",
            "matched_actual_cost":"8400000000.00","plan_change":"2650000000.00",
            "unspent_budget":"12050000000.00","current_plan_cost":"23100000550.00",
            "actual_cost":"8400000125.00","outside_budget_plan":"550.00","outside_budget_actual":"125.00"})
        self.assertEqual(comp["removed_allocation_count"],1)
        self.assertGreater(comp["changed_cell_count"],0)
        self.assertEqual(comp["new_cell_count"],2)
        self.assertEqual(len(comp["outside_budget"]),2)
        frozen_cells={row["task_id"]:row for row in comp["cells"]}
        self.assertEqual(frozen_cells[root["id"]]["matched_actual_cost"],"8400000000.00")
        self.assertNotIn(newroot["id"],frozen_cells)
        self.request("POST",url+f"/usage/{act['id']}/void",{"reason":"Correction"})
        self.assertEqual(self.request("GET",budget+"/1")["comparison"]["summary"]["matched_actual_cost"],"0.00")
        self.assertEqual(self.request("GET",budget+"/1")["snapshot"],review["snapshot"])
        self.request("POST",budget,{**payload,"expected_latest_version":1},409)
        revised=self.request("GET",budget+"/preview")
        self.assertTrue(revised["snapshot"]["partial"]) # B now unallocated
        second={**payload,"expected_digest":revised["digest"],"expected_latest_version":1,"title":"V2"}
        self.request("POST",budget,second,409)
        self.request("POST",budget,{**second,"allow_partial":True},201)
        self.assertEqual([x["version"] for x in self.request("GET",budget)],[2,1])
        self.assertEqual(self.request("GET",budget+"/1")["snapshot"],review["snapshot"])
        self.assertEqual(self.request("GET",budget+"/2")["comparison"]["summary"]["outside_budget_actual"],"0.00")
        other=self.project("BUDGET-OTHER")["id"]
        self.request("GET",f"/api/projects/{other}/cost-budgets/1",status=404)
        self.request("DELETE",f"/api/projects/{pid}",status=409)

    def test_cost_budget_exact_scope_and_integrity(self):
        from decimal import Decimal
        from models import ProjectCostBaseline
        pid=self.project("BUDGET-EXACT")["id"]
        a=self.task(pid,"A")
        # Empty weighted cell is an explicit incomplete scope, not a free cell.
        b=self.task(pid,"DRAFT",progress_type="weighted")
        url=f"/api/projects/{pid}/resources"
        budget=f"/api/projects/{pid}/cost-budgets"
        self.request("PUT",url+"/settings",{"currency":"IRR"})
        r=self.request("POST",url+"/catalog",{"code":"R","name":"Resource","category":"material","unit":"kg"},201)
        payload={"task_id":a["id"],"resource_id":r["id"],"quantity":"123456789012.345","rate":"12345678901.23"}
        p=self.request("POST",url+"/plans",payload,201)
        old=self.request("GET",budget+"/preview")
        self.assertEqual(old["snapshot"]["placeholder_task_ids"],[b["id"]])
        self.assertEqual(old["snapshot"]["budget_cost"],format((Decimal(payload["quantity"])*Decimal(payload["rate"])).quantize(Decimal(".01")),"f"))
        accept={"title":"Partial","reason":"Test","expected_digest":old["digest"],"expected_latest_version":0,"allow_partial":True}
        self.request("PUT",url+f"/plans/{p['id']}",{"quantity":"0.001","rate":"5"})
        self.request("POST",budget,accept,409)
        ready=self.request("GET",budget+"/preview")
        self.assertEqual(ready["snapshot"]["budget_cost"],"0.01")
        self.request("POST",budget,{**accept,"expected_digest":ready["digest"],"allow_partial":"true"},422)
        self.request("POST",budget,{**accept,"expected_digest":ready["digest"]},201)
        self.request("DELETE",url+f"/plans/{p['id']}")
        self.request("PUT",url+"/settings",{"currency":"EUR"},409)
        self.request("DELETE",url+f"/catalog/{r['id']}",status=409)
        result=self.request("GET",budget+"/1")
        self.assertEqual(result["comparison"]["summary"]["plan_change"],"-0.01")
        self.assertEqual(result["comparison"]["summary"]["unspent_budget"],"0.01")
        # Recreated same stable cell/resource matches the same budget line.
        self.request("POST",url+"/plans",{**payload,"quantity":"0.002","rate":"5"},201)
        result=self.request("GET",budget+"/1")
        self.assertEqual(result["comparison"]["summary"]["matched_plan_cost"],"0.01")
        self.assertEqual(result["comparison"]["removed_allocation_count"],0)
        # Integrity failure is rejected rather than silently used.
        with self.SessionLocal() as db:
            row=db.query(ProjectCostBaseline).filter_by(project_id=pid,version=1).one()
            row.snapshot={**row.snapshot,"budget_cost":"0.02"}
            db.commit()
        self.request("GET",budget+"/1",status=409)

    def test_resource_cost_lifecycle_and_cell_rollup(self):
        from datetime import datetime, timedelta, timezone
        from models import TaskResourceUsage
        today = datetime.now(timezone.utc).date()
        pid = self.project("RC-ROLLUP")["id"]
        root = self.task(pid, "ROOT", weight=100)
        sub = self.task(pid, "SUB", parent_task_id=root["id"], weight=100)
        a = self.task(pid, "A", parent_task_id=sub["id"], weight=100, progress=40)
        b = self.task(pid, "B", parent_task_id=sub["id"], weight=0, include_in_progress=False)
        url = f"/api/projects/{pid}/resources"
        self.assertIsNone(self.request("GET", url)["currency"])
        catalog = {"code":"STEEL", "name":"Steel", "category":"material", "unit":"t"}
        self.request("POST", url+"/catalog", catalog,409)
        self.request("PUT", url+"/settings", {"currency":"IRR"})
        r = self.request("POST", url+"/catalog", catalog,201)
        self.request("POST", url+"/catalog", catalog,409)
        labor = self.request("POST", url+"/catalog", {"code":"LAB","name":"Labor","category":"labor","unit":"h"},201)
        def alloc(task, rid, q, rate, status=201):
            return self.request("POST", url+"/plans", {"task_id":task["id"],"resource_id":rid,
                "quantity":q,"rate":rate},status)
        alloc(root, r["id"], "1", "3",409)
        pa=alloc(a,r["id"],"60","340000000")["id"]
        pb=alloc(b,labor["id"],"100","500000")["id"]
        alloc(a,r["id"],"60","340000000",409)
        self.request("PUT",url+"/settings",{"currency":"EUR"},409)
        self.request("PUT",url+f"/catalog/{r['id']}",{**catalog,"unit":"kg"},409)
        self.request("PUT",url+f"/catalog/{r['id']}",{**catalog,"name":"Steel revised label"})
        self.request("DELETE",url+f"/catalog/{r['id']}",status=409)
        def book(plan_id, ref, q, rate, status=201, day=today):
            return self.request("POST",url+f"/plans/{plan_id}/usage",{"usage_date":day.isoformat(),
                "reference":ref,"quantity":q,"rate":rate},status)
        actual=book(pa,"INV-1","24","350000000")
        book(pa,"INV-1","24","350000000",409)
        book(pb,"HOURS","40","520000")
        book(pa,"future","1","1",422,today+timedelta(days=1))
        book(pa,"zero","0","1",422)
        book(pa,"fraction","0.0001","1",422)
        book(pa,"float",1.01,"1",422)
        self.request("PUT",f"/api/tasks/{b['id']}",{"progress_type":"weighted"},409)
        self.request("POST","/api/tasks",{"project_id":pid,"parent_task_id":b["id"],"code":"CHILD","name":"Child"},409)
        self.request("DELETE",f"/api/projects/{pid}",status=409)
        data = self.request("GET",url)
        self.assertEqual(data["summary"],{"planned_cost":"20450000000.00","actual_cost":"8420800000.00",
            "cost_gap":"-12029200000.00","leaf_count":2,"assigned_leaf_count":2,"recorded_leaf_count":2})
        w = {r["task_id"]:r for r in data["cells"]}
        self.assertEqual(w[root["id"]]["planned_cost"],data["summary"]["planned_cost"])
        self.assertEqual(w[sub["id"]]["actual_cost"],data["summary"]["actual_cost"])
        self.assertEqual(w[b["id"]]["actual_cost"],"20800000.00")  # excluded physical leaf still contributes cost
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/progress")["progress"],40)
        # Plan revision does not affect posted actual rate, amount or history.
        self.request("PUT",url+f"/plans/{pa}",{"quantity":"70","rate":"330000000"})
        self.assertEqual(self.request("GET",url)["summary"]["actual_cost"],"8420800000.00")
        self.request("POST",url+f"/usage/{actual['id']}/void",{"reason":"Correction"})
        self.request("POST",url+f"/usage/{actual['id']}/void",{"reason":"Duplicate"},409)
        revised=book(pa,"INV-1-CORR","23","350000000")
        self.assertEqual(revised["cost"],"8050000000.00")
        self.request("DELETE",url+f"/plans/{pa}",status=409)
        snap=self.request("GET",url)
        self.assertEqual(snap["summary"]["actual_cost"],"8070800000.00")
        self.assertEqual(snap["summary"]["planned_cost"],"23150000000.00")
        self.assertEqual(sum(r["usage_count"] for r in snap["plans"]),3)
        history=self.request("GET",url+f"/plans/{pa}/usage?limit=1")
        self.assertEqual(history["total"],2)
        self.assertEqual(len(history["rows"]),1)
        full_history=self.request("GET",url+f"/plans/{pa}/usage")
        voided=next(u for u in full_history["rows"] if u["id"]==actual["id"])
        self.assertEqual(voided["cost"],"8400000000.00")
        self.assertEqual(voided["void_reason"],"Correction")
        with self.SessionLocal() as db:
            prior=db.query(TaskResourceUsage).filter_by(id=actual["id"]).one()
            self.assertEqual(prior.quantity_milli,24000)
        self.assertEqual(self.request("GET",url),snap)

    def test_resource_scope_exact_amounts_and_unused_cleanup(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from resource_routes import cost_cents
        self.assertEqual(cost_cents(1,500),1)  # 0.001 x 5.00 = 0.005 → 0.01
        self.assertEqual(cost_cents(1,499),0)
        pid=self.project("RC-PRECISION")["id"]
        other=self.project("RC-OTHER")["id"]
        a=self.task(pid,"A",weight=40)
        b=self.task(other,"B")
        url=f"/api/projects/{pid}/resources"
        foreign=f"/api/projects/{other}/resources"
        for u in (url,foreign):self.request("PUT",u+"/settings",{"currency":"IRR"})
        cat={"code":"X","name":"Precision record","category":"equipment","unit":"h"}
        ra=self.request("POST",url+"/catalog",cat,201)
        rb=self.request("POST",foreign+"/catalog",cat,201)
        payload={"task_id":a["id"],"resource_id":ra["id"],"quantity":"123456789012.345","rate":"12345678901.23"}
        self.request("POST",url+"/plans",{**payload,"task_id":b["id"]},404)
        self.request("POST",url+"/plans",{**payload,"resource_id":rb["id"]},404)
        self.request("POST",url+"/plans",{**payload,"quantity":"1000000000000"},422)
        self.request("POST",url+"/plans",{**payload,"rate":"0.001"},422)
        self.request("POST",url+"/plans",{**payload,"rate":True},422)
        self.request("POST",url+"/plans",{**payload,"quantity":"NaN"},422)
        plan=self.request("POST",url+"/plans",payload,201)
        expect=(Decimal(payload["quantity"])*Decimal(payload["rate"])).quantize(Decimal("0.01"))
        data=self.request("GET",url)
        self.assertEqual(data["summary"]["planned_cost"],format(expect,"f"))
        self.assertEqual(data["summary"]["assigned_leaf_count"],1)
        self.assertIsNone(self.request("GET",f"/api/projects/{pid}/progress")["progress"]) # draft weights don't block cost
        self.request("PUT",foreign+f"/plans/{plan['id']}",{"quantity":"1","rate":"1"},404)
        self.request("GET",foreign+f"/plans/{plan['id']}/usage",status=404)
        self.request("GET",url+f"/plans/{plan['id']}/usage?limit=201",status=422)
        self.request("DELETE",foreign+f"/catalog/{ra['id']}",status=404)
        booked=self.request("POST",url+f"/plans/{plan['id']}/usage",{"usage_date":datetime.now(timezone.utc).date().isoformat(),
            "reference":"EXACT","quantity":"0.001","rate":"5"},201)
        self.assertEqual(booked["cost"],"0.01")
        self.request("POST",foreign+f"/usage/{booked['id']}/void",{"reason":"Foreign"},404)
        self.assertEqual(self.request("GET",foreign)["summary"]["actual_cost"],"0.00")
        # An unused allocation can be removed and its catalog record corrected/deleted.
        q=self.request("POST",foreign+"/plans",{"task_id":b["id"],"resource_id":rb["id"],"quantity":"0","rate":"0"},201)
        self.request("DELETE",foreign+f"/plans/{q['id']}")
        self.request("DELETE",foreign+f"/catalog/{rb['id']}")
        self.request("PUT",foreign+"/settings",{"currency":"EUR"})
        self.request("DELETE",f"/api/projects/{other}")
        self.request("GET",foreign,status=404)

    def test_resource_assignment_and_hierarchy_serialized(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        pid=self.project("RC-RACE")["id"]
        leaf=self.task(pid,"LEAF")
        url=f"/api/projects/{pid}/resources"
        self.request("PUT",url+"/settings",{"currency":"IRR"})
        r=self.request("POST",url+"/catalog",{"code":"LAB","name":"Labor","category":"labor","unit":"h"},201)
        barrier=Barrier(2)
        def allocate():
            barrier.wait()
            return self.client.post(url+"/plans",json={"task_id":leaf["id"],"resource_id":r["id"],"quantity":"10","rate":"1"}).status_code
        def child():
            barrier.wait()
            return self.client.post("/api/tasks",json={"project_id":pid,"parent_task_id":leaf["id"],"code":"CHILD","name":"Child"}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(allocate),pool.submit(child)]
            codes=[job.result() for job in jobs]
        self.assertEqual(codes.count(409),1,codes)
        self.assertEqual(sum(code in (200,201) for code in codes),1,codes)
        result=self.request("GET",url)
        if codes[0]==201:
            self.assertEqual(result["summary"]["assigned_leaf_count"],1)
            self.assertEqual(result["summary"]["leaf_count"],1)
        else:
            self.assertEqual(result["summary"]["assigned_leaf_count"],0)
            self.assertEqual(result["summary"]["leaf_count"],1)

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
            # Measure domain/WBS reads separately from the one fixed authentication lookup.
            if statement.lstrip().upper().startswith("SELECT") and "user_sessions" not in statement.lower():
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

        # 100x100 possible leaf pairs for this FS relationship are represented
        # by hierarchy gates, not expanded into individual SQL reads/links.
        left, right = tree["children"][:2]
        self.request("POST", "/api/task-dependencies", {
            "predecessor_task_id": left["id"], "successor_task_id": right["id"],
            "dependency_type": "FS", "lag_days": 0,
        })
        selects.clear()
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            network = self.request("GET", f"/api/projects/{pid}/network-schedule")
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        self.assertEqual(network["status"], "ready")
        self.assertEqual(network["duration"], 6)
        self.assertEqual(len(network["activities"]), 1011)
        self.assertLessEqual(len(selects), 3)

        # Baselines reuse the same batched network load, not one query per cell.
        self.request("PUT", f"/api/projects/{pid}", {
            "code": "CELL-SCALE", "name": "CELL-SCALE", "start_date": "2026-12-17",
        })
        url = f"/api/projects/{pid}/schedule-baselines"
        selects.clear()
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            preview = self.request("GET", url + "/preview?source=network")
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        self.assertEqual(preview["status"], "ready")
        self.assertEqual(len(preview["snapshot"]["activities"]), 1011)
        self.assertLessEqual(len(selects), 4, f"Unexpected per-cell baseline queries: {len(selects)}")
        self.request("POST", url, {
            "source": "network", "title": "Scale", "reason": "Scale test",
            "expected_digest": preview["digest"], "expected_latest_version": 0,
        }, 201)
        selects.clear()
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            detail = self.request("GET", url + "/1")
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        self.assertEqual(len(detail["comparison"]["rows"]), 1011)
        self.assertLessEqual(len(selects), 4)
        selects.clear()
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            curve = self.request("GET", url + "/1/progress-curve")
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        self.assertIsNotNone(curve["baseline_today"])
        self.assertEqual(curve["actual_today"], 50)
        self.assertLessEqual(len(selects), 5, f"Unexpected per-cell curve queries: {len(selects)}")
        with self.SessionLocal() as db:
            db.query(self.Task).filter_by(project_id=pid).update({"progress": 0})
            db.commit()
        selects.clear()
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            forecast = self.request("POST", f"/api/projects/{pid}/schedule-forecast", {"baseline_version": 1})
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        self.assertEqual(forecast["status"], "ready", forecast["issues"])
        self.assertEqual(len(forecast["activities"]), 1011)
        self.assertLessEqual(len(selects), 7, f"Unexpected per-cell forecast queries: {len(selects)}")


    def test_network_precedence_and_float(self):
        pid = self.request("POST", "/api/projects", {
            "code": "CPM", "name": "Network", "start_date": "2026-12-18",
        })["id"]
        root = self.task(pid, "HOUSE", planned_start="2026-12-01", duration=2)
        a = self.task(pid, "A", parent_task_id=root["id"], duration=4,
                      planned_start="2026-12-24", actual_start="2026-12-25")
        b = self.task(pid, "B", parent_task_id=root["id"], duration=3)
        c = self.task(pid, "C", parent_task_id=root["id"],
                      planned_start="2026-12-17", planned_finish="2026-12-19")
        d = self.task(pid, "D", parent_task_id=root["id"], duration=4)
        e = self.task(pid, "E", parent_task_id=root["id"], duration=2)
        f = self.task(pid, "F", parent_task_id=root["id"], duration=9,
                      include_in_progress=False, weight=0)

        def link(p, s, kind, lag):
            return self.request("POST", "/api/task-dependencies", {
                "predecessor_task_id": p["id"], "successor_task_id": s["id"],
                "dependency_type": kind, "lag_days": lag,
            })["id"]
        ab = link(a, b, "FS", 1)
        ac = link(a, c, "SS", 2)
        bd = link(b, d, "FF", 1)
        de = link(d, e, "SF", 2)

        def snapshot():
            with self.SessionLocal() as db:
                return [tuple(getattr(task, col.name) for col in self.Task.__table__.columns)
                        for task in db.query(self.Task).filter_by(project_id=pid).order_by(self.Task.id)]

        before = snapshot()
        url = f"/api/projects/{pid}/network-schedule"
        result = self.request("GET", url)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["duration"], 9)
        self.assertEqual(result["finish_date"], "2026-12-28")
        rows = {row["task_id"]: row for row in result["activities"]}
        expected = [(a, 0, 3, 0, 3, 0), (b, 5, 7, 5, 7, 0),
                    (c, 2, 3, 7, 8, 5), (d, 5, 8, 5, 8, 0),
                    (e, 5, 6, 7, 8, 2), (f, 0, 8, 0, 8, 0)]
        for task, es, ef, ls, lf, slack in expected:
            row = rows[task["id"]]
            self.assertEqual((row["early_start_day"], row["early_finish_day"],
                              row["late_start_day"], row["late_finish_day"], row["total_float"]),
                             (es, ef, ls, lf, slack))
            self.assertEqual(row["critical"], slack == 0)
        self.assertEqual(rows[a["id"]]["early_start_date"], "2026-12-19")
        self.assertEqual(rows[c["id"]]["duration_source"], "dates")
        self.assertEqual(rows[root["id"]]["duration"], 9)
        self.assertIsNone(rows[root["id"]]["total_float"])
        self.assertIsNone(rows[root["id"]]["critical"])
        self.assertTrue(rows[root["id"]]["contains_critical"])
        self.assertEqual(set(result["critical_dependency_ids"]), {ab, bd})
        self.assertNotIn(ac, result["critical_dependency_ids"])
        self.assertNotIn(de, result["critical_dependency_ids"])
        self.assertEqual(snapshot(), before)
        self.assertEqual(self.request("GET", url), result)
        self.request("GET", "/api/projects/999999999/network-schedule", status=404)

    def test_network_summary_gates_and_expanded_cycle(self):
        from models import TaskDependency
        pid = self.project("CPM-CELLS")["id"]
        p = self.task(pid, "FOUNDATION")
        q = self.task(pid, "SHELL")
        p1 = self.task(pid, "P1", parent_task_id=p["id"], duration=3)
        p2 = self.task(pid, "P2", parent_task_id=p["id"], duration=5)
        q1 = self.task(pid, "Q1", parent_task_id=q["id"], duration=2)
        q2 = self.task(pid, "Q2", parent_task_id=q["id"], duration=4)
        url = f"/api/projects/{pid}/network-schedule"
        def link(a, b, kind="FS", lag=0, status=200):
            return self.request("POST", "/api/task-dependencies", {
                "predecessor_task_id": a["id"], "successor_task_id": b["id"],
                "dependency_type": kind, "lag_days": lag,
            }, status)
        relation = link(p, q, lag=1)["id"]
        result = self.request("GET", url)
        self.assertEqual(result["duration"], 10)
        self.assertEqual(result["critical_dependency_ids"], [relation])
        rows = {row["task_id"]: row for row in result["activities"]}
        self.assertEqual(rows[p["id"]]["early_finish_day"], 4)
        self.assertEqual(rows[q["id"]]["early_start_day"], 6)
        self.assertEqual(rows[p1["id"]]["total_float"], 2)
        self.assertEqual(rows[p2["id"]]["total_float"], 0)
        self.assertEqual(rows[q1["id"]]["total_float"], 2)
        self.assertEqual(rows[q2["id"]]["total_float"], 0)
        # Ordinary stored links have no cycle, but expanding the summary
        # FS relationship would create one; reject before any DB write.
        link(q2, p1, status=400)
        link(p, p1, status=400)
        self.assertEqual(self.request("GET", url), result)

        # Preserve older readiness-only links rather than silently pretending
        # summary SS/FF/SF are unambiguous in the network calculation.
        unsupported = link(p, q1, "SS")["id"]
        blocked = self.request("GET", url)
        self.assertEqual(blocked["status"], "invalid")
        self.assertEqual(blocked["activities"], [])
        self.assertIn({"code": "unsupported_summary_relation", "task_id": None, "dependency_id": unsupported}, blocked["issues"])
        self.request("DELETE", f"/api/task-dependencies/{unsupported}")
        self.assertEqual(self.request("GET", url), result)

        # A previously persisted expanded cycle is also diagnosed on GET.
        with self.SessionLocal() as db:
            bad = TaskDependency(predecessor_task_id=q2["id"], successor_task_id=p1["id"], dependency_type="FS", lag_days=0)
            db.add(bad)
            db.commit()
            bad_id = bad.id
        invalid = self.request("GET", url)
        self.assertEqual(invalid["status"], "invalid")
        self.assertIn("network_cycle", [issue["code"] for issue in invalid["issues"]])
        self.assertEqual(invalid["activities"], [])
        self.request("DELETE", f"/api/task-dependencies/{bad_id}")
        self.assertEqual(self.request("GET", url), result)

        # A relationship may cross between a leaf and a composite in either direction.
        leaf = self.task(pid, "START", duration=2)
        end = self.task(pid, "END", duration=1)
        link(leaf, p)
        link(q, end)
        result = self.request("GET", url)
        self.assertEqual(result["duration"], 13)
        self.assertIsNone(result["finish_date"])
        self.assertIn("no_reference", [warning["code"] for warning in result["warnings"]])

    def test_network_draft_and_calendar_diagnostics(self):
        pid = self.project("CPM-DRAFT")["id"]
        url = f"/api/projects/{pid}/network-schedule"
        self.assertEqual(self.request("GET", url)["status"], "empty")
        a = self.task(pid, "A")
        b = self.task(pid, "B", duration=2)
        w = self.task(pid, "W", progress_type="weighted", duration=4)
        result = self.request("GET", url)
        self.assertEqual(result["status"], "incomplete")
        self.assertIsNone(result["duration"])
        self.assertEqual(result["activities"], [])
        self.assertEqual({issue["code"] for issue in result["issues"]},
                         {"empty_summary", "missing_duration"})
        self.request("PUT", f"/api/tasks/{a['id']}", {"duration": 3})
        self.task(pid, "W1", parent_task_id=w["id"], duration=1)
        result = self.request("GET", url)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["duration"], 3)
        self.assertIn("no_dependencies", [warning["code"] for warning in result["warnings"]])
        with self.SessionLocal() as db:
            row = db.get(self.Task, b["id"])
            row.planned_start = "2026-12-19"
            row.planned_finish = "2026-12-19"
            db.commit()
        result = self.request("GET", url)
        self.assertEqual(result["status"], "ready")
        self.assertIn("stored_plan_conflict", [warning["code"] for warning in result["warnings"]])
        self.request("PUT", f"/api/projects/{pid}", {
            "code": "CPM-DRAFT", "name": "CPM-DRAFT", "start_date": "9999-12-31",
        })
        result = self.request("GET", url)
        self.assertEqual(result["duration"], 3)
        self.assertIsNone(result["finish_date"])
        self.assertIn("calendar_overflow", [warning["code"] for warning in result["warnings"]])

        # Malformed date-only input, legacy cross-project dependency, and
        # invalid hierarchy must not yield a plausible but false projection.
        with self.SessionLocal() as db:
            row = db.get(self.Task, a["id"])
            row.duration = None
            row.planned_start = "not-a-date"
            row.planned_finish = "2026-12-20"
            db.commit()
        self.assertIn("invalid_duration", [issue["code"] for issue in self.request("GET", url)["issues"]])
        from models import TaskDependency
        another = self.task(self.project("CPM-OTHER")["id"], "OTHER", duration=1)
        with self.SessionLocal() as db:
            link = TaskDependency(predecessor_task_id=another["id"], successor_task_id=b["id"], dependency_type="FS", lag_days=0)
            db.add(link)
            db.commit()
        result = self.request("GET", url)
        self.assertEqual(result["status"], "invalid")
        self.assertIn("invalid_dependency", [issue["code"] for issue in result["issues"]])
        with self.SessionLocal() as db:
            db.get(self.Task, a["id"]).parent_task_id = a["id"]
            db.commit()
        self.assertIn("invalid_hierarchy", [issue["code"] for issue in self.request("GET", url)["issues"]])

    def test_network_randomized_against_exhaustive_schedules(self):
        from itertools import product
        from random import Random
        from types import SimpleNamespace
        from network_service import calculate_network

        rng = Random(829)
        for _ in range(60):
            durations = [rng.randint(1, 3) for _ in range(3)]
            tasks = [SimpleNamespace(id=i, parent_task_id=None, duration=d,
                         planned_start=None, planned_finish=None, actual_start=None,
                         actual_finish=None, progress_type="manual")
                     for i, d in enumerate(durations)]
            links = []
            for p, s in [(0, 1), (0, 2), (1, 2)]:
                if rng.random() < 0.8:
                    links.append(SimpleNamespace(id=len(links), predecessor_task_id=p,
                        successor_task_id=s, dependency_type=rng.choice(["FS","SS","FF","SF"]),
                        lag_days=rng.randint(0, 2)))
            result = calculate_network(SimpleNamespace(id=1, start_date=None), tasks, links)
            self.assertEqual(result["status"], "ready")

            def feasible(h):
                for starts in product(*(range(max(0, h - d + 1)) for d in durations)):
                    good = True
                    for link in links:
                        p, s = link.predecessor_task_id, link.successor_task_id
                        pred_event = starts[p] + (durations[p] if link.dependency_type[0] == "F" else 0)
                        succ_event = starts[s] + (durations[s] if link.dependency_type[1] == "F" else 0)
                        if succ_event < pred_event + link.lag_days:
                            good = False
                            break
                    if good:
                        yield starts
            self.assertEqual(list(feasible(result["duration"] - 1)), [])
            solutions = list(feasible(result["duration"]))
            self.assertTrue(solutions)
            for row in result["activities"]:
                task_id = row["task_id"]
                self.assertEqual(row["early_start_day"], min(t[task_id] for t in solutions))
                self.assertEqual(row["late_start_day"], max(t[task_id] for t in solutions))

        # In a cellular FS constraint the min successor start must exceed
        # the max predecessor finish. Check gates versus literal expansion,
        # including a separate leaf relationship with SS/FF/SF semantics.
        for _ in range(20):
            durations = [rng.randint(1, 3) for _ in range(4)]
            tasks = [SimpleNamespace(id=i, parent_task_id=10 if i < 2 else 11,
                         duration=d, planned_start=None, planned_finish=None,
                         actual_start=None, actual_finish=None, progress_type="manual")
                     for i, d in enumerate(durations)]
            tasks += [SimpleNamespace(id=10, parent_task_id=None), SimpleNamespace(id=11, parent_task_id=None)]
            lag = rng.randint(0, 2)
            kind = rng.choice(["SS","FF","SF"])
            lag2 = rng.randint(0, 2)
            links = [
                SimpleNamespace(id=1, predecessor_task_id=10, successor_task_id=11,
                                dependency_type="FS", lag_days=lag),
                SimpleNamespace(id=2, predecessor_task_id=0, successor_task_id=3,
                                dependency_type=kind, lag_days=lag2),
            ]
            result = calculate_network(SimpleNamespace(id=1, start_date=None), tasks, links)
            self.assertEqual(result["status"], "ready")
            horizon = result["duration"]
            def feasible_summary(h):
                for starts in product(*(range(max(0, h-d+1)) for d in durations)):
                    if min(starts[2:]) < max(starts[i]+durations[i] for i in (0,1))+lag:
                        continue
                    p_event = starts[0] + (durations[0] if kind[0] == "F" else 0)
                    s_event = starts[3] + (durations[3] if kind[1] == "F" else 0)
                    if s_event >= p_event + lag2:
                        yield starts
            self.assertFalse(list(feasible_summary(horizon-1)))
            solutions = list(feasible_summary(horizon))
            self.assertTrue(solutions)
            for row in result["activities"]:
                task_id = row["task_id"]
                if task_id < 4:
                    self.assertEqual(row["early_start_day"], min(t[task_id] for t in solutions))
                    self.assertEqual(row["late_start_day"], max(t[task_id] for t in solutions))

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


    def test_schedule_baseline_versions_and_variance(self):
        pid = self.request("POST", "/api/projects", {
            "code": "BASE-V", "name": "Versioned plan", "start_date": "2026-12-17",
        })["id"]
        root = self.task(pid, "ROOT")
        a = self.task(pid, "A", parent_task_id=root["id"], weight=50, duration=2, planned_start="2026-12-17")
        b = self.task(pid, "B", parent_task_id=root["id"], weight=50, duration=2, planned_start="2026-12-20")
        link = self.request("POST", "/api/task-dependencies", {
            "predecessor_task_id": a["id"], "successor_task_id": b["id"], "dependency_type": "FS", "lag_days": 0,
        })
        url = f"/api/projects/{pid}/schedule-baselines"
        self.assertEqual(self.request("GET", url), [])

        def persisted_tasks():
            with self.SessionLocal() as db:
                return [tuple(getattr(task, col.name) for col in self.Task.__table__.columns)
                        for task in db.query(self.Task).filter_by(project_id=pid).order_by(self.Task.id)]

        before = persisted_tasks()
        review = self.request("GET", url + "/preview?source=recorded")
        self.assertEqual(review["status"], "ready")
        self.assertEqual(review["snapshot"]["duration"], 4)
        self.assertEqual(review["snapshot"]["dependencies"][0]["id"], link["id"])
        self.assertEqual(review["snapshot"]["activities"][0]["planned_finish"], "2026-12-21")
        payload = {
            "source": "recorded", "title": "Original plan", "reason": "Initial acceptance",
            "expected_digest": review["digest"], "expected_latest_version": 0,
        }
        version = self.request("POST", url, payload, 201)
        self.assertEqual(version["version"], 1)
        self.assertEqual(before, persisted_tasks())
        first = self.request("GET", url + "/1")
        self.assertEqual(first["snapshot"], review["snapshot"])
        self.assertEqual(first["comparison"]["rows"][0]["planned_finish_variance"], 0)
        self.assertIsNone(first["comparison"]["rows"][0]["actual_finish_variance"])
        self.request("POST", url, payload, 409)  # stale version
        self.request("POST", url, {**payload, "expected_latest_version": 1}, 409)  # duplicate
        self.request("PUT", url + "/1", {"title": "Changed"}, 405)
        self.request("DELETE", url + "/1", status=405)
        self.request("DELETE", f"/api/projects/{pid}", status=409)
        other = self.project("BASE-OTHER")["id"]
        self.request("GET", f"/api/projects/{other}/schedule-baselines/1", status=404)

        self.request("PUT", f"/api/tasks/{a['id']}", {
            "progress": 25, "actual_start": "2026-12-17", "actual_finish": "2026-12-20",
        })
        self.assertEqual(self.request("GET", url + "/preview")["digest"], review["digest"])
        self.request("PUT", f"/api/tasks/{b['id']}", {"planned_start": "2026-12-22"})
        latest = self.request("GET", url + "/1")
        compared = {row["task_id"]: row for row in latest["comparison"]["rows"]}
        self.assertEqual(compared[a["id"]]["actual_finish_variance"], 1)
        self.assertEqual(compared[b["id"]]["planned_finish_variance"], 2)
        self.assertEqual(latest["snapshot"], first["snapshot"])
        self.request("POST", url, {**payload, "expected_latest_version": 1}, 409)
        second = self.request("GET", url + "/preview?source=network")
        self.assertEqual(second["status"], "ready")
        self.assertEqual(second["snapshot"]["activities"][0]["planned_finish"], "2026-12-21")
        before = persisted_tasks()
        self.request("POST", url, {
            **payload, "source": "network", "title": "Revised network",
            "reason": "Alternative schedule explicitly accepted",
            "expected_digest": second["digest"], "expected_latest_version": 1,
        }, 201)
        self.assertEqual(before, persisted_tasks())
        versions = self.request("GET", url)
        self.assertEqual([x["version"] for x in versions], [2, 1])
        self.assertNotIn("snapshot", versions[0])
        self.assertEqual(self.request("GET", url + "/1")["snapshot"], first["snapshot"])
        self.assertEqual(self.request("GET", url + "/2")["snapshot"], second["snapshot"])

        new = self.task(pid, "NEW", parent_task_id=root["id"], duration=1,
                        planned_start="2026-12-24", weight=0, include_in_progress=False)
        self.request("PUT", f"/api/projects/{pid}", {"code": "BASE-V", "name": "Versioned plan", "start_date": "2026-12-15"})
        changed = self.request("GET", url + "/1")
        self.assertTrue(changed["reference_changed"])
        compared = {row["task_id"]: row for row in changed["comparison"]["rows"]}
        self.assertEqual(compared[root["id"]]["status"], "scope_changed")
        self.assertIsNone(compared[root["id"]]["planned_finish_variance"])
        self.assertEqual(compared[b["id"]]["planned_finish_variance"], 2)
        self.assertEqual(changed["comparison"]["new_tasks"][0]["task_id"], new["id"])
        self.assertEqual(changed["snapshot"], first["snapshot"])

    def test_schedule_baseline_diagnostics_and_stale_review(self):
        pid = self.project("BASE-BLOCK")["id"]
        url = f"/api/projects/{pid}/schedule-baselines"
        self.assertEqual(self.request("GET", url + "/preview")["issues"][0]["code"], "baseline_empty")
        a = self.task(pid, "A", duration=2)
        self.assertEqual(self.request("GET", url + "/preview?source=network")["issues"][0]["code"], "baseline_reference_required")
        self.request("PUT", f"/api/projects/{pid}", {"code": "BASE-BLOCK", "name": "BASE-BLOCK", "start_date": "2026-12-17"})
        self.assertEqual(self.request("GET", url + "/preview")["status"], "blocked")
        review = self.request("GET", url + "/preview?source=network")
        self.assertEqual(review["status"], "ready")
        payload = {"source": "network", "title": "Proposed", "reason": "Review",
                   "expected_digest": review["digest"], "expected_latest_version": 0}
        self.request("PUT", f"/api/tasks/{a['id']}", {"duration": 3, "planned_start": "2026-12-17"})
        self.request("POST", url, payload, 409)
        self.assertEqual(self.request("GET", url), [])
        b = self.task(pid, "B", duration=1, planned_start="2026-12-19")
        self.request("POST", "/api/task-dependencies", {
            "predecessor_task_id": a["id"], "successor_task_id": b["id"], "dependency_type": "FS", "lag_days": 1,
        })
        blocked = self.request("GET", url + "/preview?source=recorded")
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("baseline_link_conflict", [x["code"] for x in blocked["issues"]])
        self.assertIsNone(blocked["snapshot"])
        projected = self.request("GET", url + "/preview?source=network")
        self.assertEqual(projected["status"], "ready")
        self.assertEqual(projected["snapshot"]["activities"][-1]["planned_start"], "2026-12-22")
        self.request("POST", url, {**payload, "expected_digest": projected["digest"], "reason": "  "}, 422)
        self.request("POST", url, {**payload, "expected_digest": projected["digest"]}, 201)
        self.request("PUT", f"/api/tasks/{a['id']}", {"planned_start": "2026-12-18"})
        rejected = self.request("GET", url + "/preview?source=recorded")
        self.assertIn("baseline_working_boundary", [x["code"] for x in rejected["issues"]])
        huge = self.task(pid, "HUGE", duration=4_000_000)
        overflow = self.request("GET", url + "/preview?source=network")
        self.assertEqual(overflow["status"], "blocked")
        self.assertIn("baseline_calendar_unavailable", [x["code"] for x in overflow["issues"]])
        self.assertEqual(len(self.request("GET", url)), 1)

    def test_schedule_baseline_simultaneous_acceptance_and_integrity(self):
        from concurrent.futures import ThreadPoolExecutor
        from models import ProjectScheduleBaseline
        pid = self.request("POST", "/api/projects", {
            "code": "BASE-RACE", "name": "Concurrent approval", "start_date": "2026-12-17",
        })["id"]
        self.task(pid, "A", duration=2)
        url = f"/api/projects/{pid}/schedule-baselines"
        review = self.request("GET", url + "/preview?source=network")
        data = {"source": "network", "title": "Concurrent", "reason": "Test",
                "expected_digest": review["digest"], "expected_latest_version": 0}
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda _: self.client.post(url, json=data).status_code, range(2)))
        self.assertEqual(sorted(codes), [201, 409])
        self.assertEqual(len(self.request("GET", url)), 1)
        # Simulate unauthorized database-level corruption in the isolated
        # test database; the read API must detect it rather than show false data.
        with self.SessionLocal() as db:
            row = db.query(ProjectScheduleBaseline).filter_by(project_id=pid, version=1).one()
            row.snapshot = {**row.snapshot, "project_name": "Corrupted"}
            db.commit()
        self.request("GET", url + "/1", status=409)


    def test_progress_curve_uniform_working_days_and_sampling(self):
        from datetime import date, timedelta
        from random import Random
        from calendar_service import DEFAULT_WORKING_WEEKDAYS, count_working_days
        from progress_curve_service import LinearCurve, effective_weights, sampled_dates

        rows = [
            {"task_id": 1, "parent_task_id": None, "weight": 60, "include_in_progress": True, "composite": True},
            {"task_id": 2, "parent_task_id": None, "weight": 40, "include_in_progress": True, "composite": False},
            {"task_id": 3, "parent_task_id": 1, "weight": 25, "include_in_progress": True, "composite": False},
            {"task_id": 4, "parent_task_id": 1, "weight": 75, "include_in_progress": True, "composite": False},
            {"task_id": 5, "parent_task_id": None, "weight": 99, "include_in_progress": False, "composite": True},
        ]
        weights, issues = effective_weights({"activities": rows})
        self.assertEqual(weights, {2: 40, 3: 15, 4: 45})
        self.assertEqual(issues, [])
        rows[3]["weight"] = 65
        self.assertEqual(effective_weights({"activities": rows})[1][0]["task_id"], 1)

        # Verify the event-sweep against direct inclusive working-day counting.
        start = date(2026, 12, 17)
        rng = Random(82)
        for _ in range(60):
            intervals = []
            for n in range(5):
                s = start + timedelta(days=rng.randrange(12))
                f = s + timedelta(days=rng.randrange(1, 15))
                intervals.append((s, f, 20))
            curve = LinearCurve(intervals, DEFAULT_WORKING_WEEKDAYS)
            for i in range(-2, 35):
                day = start + timedelta(days=i)
                expected = sum(weight * count_working_days(s, min(f, day)) / count_working_days(s, f)
                               for s, f, weight in intervals if day >= s)
                self.assertAlmostEqual(curve.at(day), round(expected, 2), places=2)
        curve = LinearCurve([(start, date(2026, 12, 20), 100)], DEFAULT_WORKING_WEEKDAYS)
        self.assertEqual([curve.at(start + timedelta(days=i)) for i in range(4)], [33.33, 33.33, 66.67, 100])
        days, sampled = sampled_dates([(date.min, date.max, 100)], start, [])
        self.assertTrue(sampled)
        self.assertLessEqual(len(days), 242)
        self.assertIn(start, days)
        self.assertEqual(days[0], date.min)
        self.assertEqual(days[-1], date.max)

    def test_progress_curve_versioned_observations_and_scope(self):
        from datetime import datetime, timezone, timedelta
        from models import ProjectBaselineProgressObservation
        today = datetime.now(timezone.utc).date()
        start = today - timedelta(days=(today.weekday() - 3) % 7 + 7)
        day = lambda offset: (start + timedelta(days=offset)).isoformat()
        pid = self.request("POST", "/api/projects", {
            "code": "CURVE-V", "name": "Curve project", "start_date": day(0),
        })["id"]
        root = self.task(pid, "ROOT")
        a = self.task(pid, "A", parent_task_id=root["id"], weight=60, progress=50,
                      duration=3, planned_start=day(0))
        b = self.task(pid, "B", parent_task_id=root["id"], weight=40, progress_type="quantity",
                      duration=2, planned_start=day(4))
        qty = self.request("POST", "/api/task-quantities", {
            "task_id": b["id"], "unit": "m3", "original_quantity": 100,
            "planned_quantity": 100, "actual_quantity": 25,
        })
        url = f"/api/projects/{pid}/schedule-baselines"
        review = self.request("GET", url + "/preview")
        self.request("POST", url, {"source": "recorded", "title": "Original", "reason": "Test",
            "expected_digest": review["digest"], "expected_latest_version": 0}, 201)
        curve_url = url + "/1/progress-curve"
        obs_url = url + "/1/progress-observations"
        def get():
            return self.request("GET", curve_url)
        def record(curve, status=201):
            return self.request("POST", obs_url, {"expected_digest": curve["review_digest"], "note": "Checked"}, status)

        def persisted_tasks():
            with self.SessionLocal() as db:
                return [tuple(getattr(task, col.name) for col in self.Task.__table__.columns)
                        for task in db.query(self.Task).filter_by(project_id=pid).order_by(self.Task.id)]

        before = persisted_tasks()
        curve = get()
        self.assertEqual(curve["as_of_date"], datetime.now(timezone.utc).date().isoformat())
        points = {row["date"]: row["baseline"] for row in curve["points"]}
        self.assertEqual([points[d] for d in (day(0), day(1), day(2), day(3), day(4), day(5))],
                         [20, 20, 40, 60, 80, 100])
        self.assertEqual(curve["actual_today"], 40)
        self.assertAlmostEqual(sum(row["weight"] for row in curve["live_leaves"]), 100)
        self.assertAlmostEqual(sum(row["weight"] * row["progress"] / 100 for row in curve["live_leaves"]), 40)
        self.assertEqual(curve["observations"], [])
        self.assertEqual(curve["history"], [])
        first = record(curve)
        self.assertEqual(before, persisted_tasks())
        self.assertEqual(self.request("GET", obs_url + "/" + str(first["id"]))["snapshot"]["actual_progress"], 40)
        self.assertEqual(get()["observations"][0]["progress"], 40)
        record(curve, 409)  # reused/stale review
        record(get(), 409)  # unchanged values still duplicate
        stale = get()
        self.request("PUT", f"/api/tasks/{a['id']}", {"progress": 80})
        record(stale, 409)
        self.assertEqual(get()["actual_today"], 58)
        record(get())
        self.request("PUT", f"/api/tasks/{a['id']}", {"progress": 50})
        record(get())  # a genuine same-day reversal is permitted
        observed = get()
        self.assertEqual(len(observed["history"]), 3)
        self.assertEqual([row["progress"] for row in observed["history"]], [40, 58, 40])
        self.assertEqual(len(observed["observations"]), 1)
        self.assertEqual(observed["observations"][0]["progress"], 40)

        # Current weights do not rewrite the frozen comparison basis.
        self.request("PUT", f"/api/tasks/{a['id']}", {"weight": 50, "planned_start": day(2)})
        self.request("PUT", f"/api/tasks/{b['id']}", {"weight": 50})
        changed = get()
        self.assertEqual(changed["actual_today"], 40)
        self.assertIn("frozen_weights_used", [item["code"] for item in changed["warnings"]])
        self.assertNotEqual(changed["points"], curve["points"])
        # Creating a new cell invalidates current/actual comparability, but
        # never deletes old baseline or actual observations.
        self.task(pid, "NEW", parent_task_id=root["id"], weight=0, include_in_progress=False,
                  duration=1, planned_start=day(7))
        changed = get()
        self.assertIsNone(changed["actual_today"])
        self.assertIsNone(changed["current_today"])
        self.assertIsNone(changed["review_digest"])
        self.assertIsNotNone(changed["baseline_today"])
        self.assertEqual(len(changed["history"]), 3)
        self.assertEqual(self.request("GET", url + "/1")["snapshot"], review["snapshot"])
        with self.SessionLocal() as db:
            self.assertEqual(db.query(ProjectBaselineProgressObservation).count(), 3)

    def test_progress_curve_draft_weights_quantity_and_isolation(self):
        pid = self.request("POST", "/api/projects", {
            "code": "CURVE-DRAFT", "name": "Draft", "start_date": "2026-12-17",
        })["id"]
        a = self.task(pid, "A", duration=3, weight=40, progress_type="quantity")
        url = f"/api/projects/{pid}/schedule-baselines"
        def accept(version):
            review = self.request("GET", url + "/preview?source=network")
            self.request("POST", url, {"source": "network", "title": f"V{version}", "reason": "Test",
                "expected_digest": review["digest"], "expected_latest_version": version-1}, 201)
        accept(1)
        draft = self.request("GET", url + "/1/progress-curve")
        self.assertIsNone(draft["baseline_today"])
        self.assertEqual(draft["weight_issues"][0]["code"], "weights_incomplete")
        self.assertIsNone(draft["review_digest"])
        self.assertIsNone(self.request("GET", url + "/1/cellular-variance")["summary"]["net_gap_pp"])
        self.request("PUT", f"/api/tasks/{a['id']}", {"weight": 100})
        accept(2)
        current = self.request("GET", url + "/2/progress-curve")
        self.assertIsNotNone(current["baseline_today"])
        self.assertIsNone(current["actual_today"])
        self.assertIn("quantity_unavailable", [x["code"] for x in current["actual_issues"]])
        self.assertIsNone(self.request("GET", url + "/2/cellular-variance")["summary"]["gross_behind_pp"])
        self.request("POST", url + "/2/progress-observations", {"expected_digest": "0"*64, "note": "Test"}, 409)
        other = self.project("CURVE-OTHER")["id"]
        self.request("GET", f"/api/projects/{other}/schedule-baselines/2/progress-curve", status=404)
        self.request("GET", url + "/2/progress-observations/12345", status=404)


    def test_cellular_variance_reconciliation_and_scope(self):
        from datetime import datetime, timezone, timedelta
        from calendar_service import date_from_working_day_offset
        from models import ProjectScheduleBaseline, ProjectBaselineProgressObservation
        today = datetime.now(timezone.utc).date()
        start = today - timedelta(days=14)
        day = lambda n: date_from_working_day_offset(start, n).isoformat()
        # The baseline requires working dates, even when ten days ahead is Friday.
        future = date_from_working_day_offset(today + timedelta(days=10), 0).isoformat()
        pid = self.request("POST", "/api/projects", {
            "code": "V-ROLLUP", "name": "Variance", "start_date": start.isoformat(),
        })["id"]
        root = self.task(pid, "ROOT", weight=70)
        ahead = self.task(pid, "AHEAD", weight=30, planned_start=future, duration=2, progress=50)
        sub = self.task(pid, "SUB", parent_task_id=root["id"], weight=60)
        a = self.task(pid, "A", parent_task_id=sub["id"], weight=50, planned_start=day(0), duration=2, progress=50)
        b = self.task(pid, "B", parent_task_id=sub["id"], weight=50, planned_start=future, duration=2, progress=25)
        c = self.task(pid, "C", parent_task_id=root["id"], weight=40, planned_start=day(0), duration=3, progress=75)
        excluded = self.task(pid, "EXCLUDED", parent_task_id=sub["id"], weight=99,
                             include_in_progress=False, planned_start=day(0), duration=1, progress=0)
        url = f"/api/projects/{pid}/schedule-baselines"
        review = self.request("GET", url + "/preview")
        self.request("POST", url, {"source": "recorded", "title": "Original", "reason": "Test",
            "expected_digest": review["digest"], "expected_latest_version": 0}, 201)
        self.request("PUT", f"/api/tasks/{a['id']}", {"planned_start": future})
        # Scope and weights remain frozen, despite edited current weights.
        self.request("PUT", f"/api/tasks/{b['id']}", {"weight": 40})
        def persisted():
            with self.SessionLocal() as db:
                return [[tuple(getattr(row, col.name) for col in model.__table__.columns)
                         for row in db.query(model).order_by(model.id)]
                        for model in (self.Task, self.Project, ProjectScheduleBaseline, ProjectBaselineProgressObservation)]
        before = persisted()
        get = lambda: self.request("GET", url + "/1/cellular-variance")
        analysis = get()
        self.assertEqual(persisted(), before)
        s = analysis["summary"]
        # A deficit 10.5, B surplus 5.25, C deficit 7, AHEAD surplus 15.
        self.assertAlmostEqual(s["gross_behind_pp"], 17.5)
        self.assertAlmostEqual(s["gross_ahead_pp"], 20.25)
        self.assertAlmostEqual(s["net_gap_pp"], -2.75)
        self.assertAlmostEqual(s["plan_shift_pp"], 21)
        self.assertAlmostEqual(s["execution_gap_pp"], -23.75)
        self.assertAlmostEqual(s["net_gap_pp"], s["plan_shift_pp"] + s["execution_gap_pp"])
        by_id = {r["task_id"]: r for r in analysis["rows"]}
        self.assertEqual(by_id[excluded["id"]]["weight"], 0)
        self.assertIsNone(by_id[excluded["id"]]["net_gap_pp"])
        self.assertIsNone(by_id[excluded["id"]]["actual_finish_slip_days"])
        self.assertAlmostEqual(by_id[sub["id"]]["gross_behind_pp"], 10.5)
        self.assertAlmostEqual(by_id[sub["id"]]["gross_ahead_pp"], 5.25)
        self.assertAlmostEqual(by_id[root["id"]]["share_of_gross_behind"], 100)
        self.assertAlmostEqual(by_id[a["id"]]["share_of_gross_behind"], 60)
        self.assertGreater(by_id[a["id"]]["planned_finish_slip_days"], 0)
        for group in ([r for r in analysis["rows"] if not r["composite"]],
                      [r for r in analysis["rows"] if r["parent_task_id"] is None]):
            for key in ("net_gap_pp", "plan_shift_pp", "execution_gap_pp", "gross_behind_pp", "gross_ahead_pp", "weight"):
                self.assertAlmostEqual(sum(r[key] or 0 for r in group), s[key])
        self.assertIn("frozen_weights_used", [i["code"] for i in analysis["warnings"]])
        curve = self.request("GET", url + "/1/progress-curve")
        for key, curve_key in (("baseline_percent","baseline_today"), ("current_percent","current_today"), ("actual_percent","actual_today")):
            self.assertEqual(s[key], curve[curve_key])

        # An invalid current interval prevents a fabricated execution split,
        # without destroying the independent baseline-to-actual comparison.
        self.request("PUT", f"/api/tasks/{a['id']}", {"planned_start": None, "planned_finish": None})
        invalid = get()["summary"]
        self.assertIsNone(invalid["plan_shift_pp"])
        self.assertIsNone(invalid["execution_gap_pp"])
        self.assertAlmostEqual(invalid["net_gap_pp"], -2.75)
        self.task(pid, "NEW", weight=0, include_in_progress=False, planned_start=day(0), duration=1)
        changed = get()
        self.assertIsNone(changed["summary"]["net_gap_pp"])
        self.assertIsNone(changed["summary"]["gross_behind_pp"])
        self.assertTrue(all(r["net_gap_pp"] is None for r in changed["rows"]))
        self.assertEqual(self.request("GET", url + "/1")["snapshot"], review["snapshot"])
        other = self.project("VAR-OTHER")["id"]
        self.request("GET", f"/api/projects/{other}/schedule-baselines/1/cellular-variance", status=404)

    def test_variance_sensitivity_nonadditive_and_bound(self):
        from datetime import datetime, timezone, timedelta
        from calendar_service import date_from_working_day_offset, count_working_days
        today = datetime.now(timezone.utc).date()
        day = lambda n: date_from_working_day_offset(today, n)
        floor = count_working_days(today, today)
        pid = self.request("POST", "/api/projects", {
            "code": "V-TIME", "name": "Parallel paths", "start_date": today.isoformat(),
        })["id"]
        # Two equal parallel critical paths: one shorter path alone cannot
        # improve the project finish. A joint scenario can.
        a = self.task(pid, "A", duration=3, weight=50)
        b = self.task(pid, "B", duration=3, weight=50)
        url = f"/api/projects/{pid}/schedule-forecast"
        inputs = [{"task_id": r["id"], "remaining_days": 3} for r in (a,b)]
        full = self.request("POST", url, {"inputs":inputs, "analyze_sensitivity":True})
        self.assertEqual(full["forecast_finish"], day(floor+2).isoformat())
        self.assertEqual([r["gain_calendar_days"] for r in full["sensitivity"]["rows"]], [0,0])
        self.assertTrue(all(r["critical"] for r in full["activities"]))
        shortened = self.request("POST", url, {"inputs":[{**r,"remaining_days":2} for r in inputs]})
        self.assertLess(shortened["forecast_finish"], full["forecast_finish"])
        self.assertNotIn("sensitivity", shortened)
        # One nonparallel release bound and one day of remaining work
        # can affect the result differently. Existing input values stay intact.
        release = day(floor+5).isoformat()
        payload = {"inputs":[{**inputs[0],"not_before":release}, inputs[1]],"analyze_sensitivity":True}
        delayed = self.request("POST", url, payload)
        by_kind = {r["kind"]:r for r in delayed["sensitivity"]["rows"] if r["task_id"]==a["id"]}
        self.assertGreater(by_kind["release"]["gain_calendar_days"], 0)
        self.assertGreater(by_kind["remaining"]["gain_calendar_days"], 0)
        self.assertEqual(by_kind["release"]["to"], (today+timedelta(days=1)).isoformat())
        self.assertEqual(self.request("POST", url, payload), delayed)
        for i in range(21):
            t = self.task(pid, f"Extra{i}", duration=2, include_in_progress=False)
            inputs.append({"task_id":t["id"],"remaining_days":2})
        bounded = self.request("POST", url, {"inputs":inputs, "analyze_sensitivity":True})
        self.assertEqual(bounded["sensitivity"]["total_tests"], 23)
        self.assertEqual(len(bounded["sensitivity"]["rows"]),20)
        self.request("POST", url, {"analyze_sensitivity":"true"}, 422)

    def test_forecast_scenario_cellular_release_and_read_only(self):
        from datetime import date, datetime, timedelta, timezone
        from calendar_service import date_from_working_day_offset, count_working_days
        from models import ProjectScheduleBaseline, TaskExecutionConstraint

        today = datetime.now(timezone.utc).date()
        ref = today - timedelta(days=14)
        day = lambda n: date_from_working_day_offset(ref, n).isoformat()
        floor = count_working_days(ref, today)
        pid = self.request("POST", "/api/projects", {
            "code": "FCST", "name": "Forecast", "start_date": ref.isoformat(),
        })["id"]
        root = self.task(pid, "ROOT")
        a = self.task(pid, "A", parent_task_id=root["id"], duration=2, planned_start=day(0),
                      actual_start=day(0), actual_finish=day(1), status="completed", progress=100)
        b = self.task(pid, "B", parent_task_id=root["id"], duration=5, planned_start=day(2),
                      actual_start=day(2), progress=50)
        c = self.task(pid, "C", parent_task_id=root["id"], duration=2, planned_start=day(7))
        d = self.task(pid, "D", duration=1, planned_start=day(floor+1), include_in_progress=False)
        e = self.task(pid, "E", duration=2)
        def link(p, s, lag=0, kind="FS"):
            return self.request("POST", "/api/task-dependencies", {
                "predecessor_task_id": p["id"], "successor_task_id": s["id"],
                "dependency_type": kind, "lag_days": lag,
            })
        link(a, b)
        link(b, c)
        link(root, e, 1)
        baseline_url = f"/api/projects/{pid}/schedule-baselines"
        review = self.request("GET", baseline_url + "/preview?source=network")
        baseline = self.request("POST", baseline_url, {
            "source": "network", "title": "Forecast test baseline", "reason": "Test",
            "expected_digest": review["digest"], "expected_latest_version": 0,
        }, 201)
        constraint = self.request("POST", f"/api/tasks/{root['id']}/execution-constraints",
                                  {"description": "Access must become available"}, 201)
        url = f"/api/projects/{pid}/schedule-forecast"
        blocked = self.request("POST", url, {"baseline_version": 1})
        self.assertEqual(blocked["status"], "blocked")
        self.assertIsNone(blocked["forecast_finish"])
        self.assertEqual({i["code"] for i in blocked["issues"]}, {"remaining_required", "release_required"})

        payload = {"baseline_version": 1, "inputs": [
            {"task_id": root["id"], "not_before": day(floor+2)},
            {"task_id": b["id"], "remaining_days": 3},
        ]}
        def persisted():
            with self.SessionLocal() as db:
                return [[tuple(getattr(row, col.name) for col in model.__table__.columns)
                         for row in db.query(model).order_by(model.id)]
                        for model in (self.Task, self.Project, ProjectScheduleBaseline, TaskExecutionConstraint)]
        before = persisted()
        result = self.request("POST", url, payload)
        self.assertEqual(before, persisted())
        self.assertEqual(result["status"], "ready", result)
        rows = {r["task_id"]: r for r in result["activities"]}
        self.assertEqual(rows[a["id"]]["forecast_finish"], day(1))
        self.assertIsNone(rows[a["id"]]["total_float"])
        self.assertEqual(rows[b["id"]]["forecast_start"], day(2))
        self.assertEqual(rows[b["id"]]["work_start"], day(floor+2))
        self.assertEqual(rows[b["id"]]["forecast_finish"], day(floor+4))
        self.assertEqual(rows[c["id"]]["work_start"], day(floor+5))
        self.assertEqual(rows[root["id"]]["forecast_finish"], day(floor+6))
        self.assertEqual(rows[e["id"]]["work_start"], day(floor+8))
        self.assertEqual(result["forecast_finish"], day(floor+9))
        self.assertEqual(rows[d["id"]]["work_start"], day(floor+1))
        self.assertGreater(rows[d["id"]]["total_float"], 0)
        self.assertTrue(rows[b["id"]]["critical"])
        self.assertEqual(result["finish_variance_days"],
                         (date.fromisoformat(day(floor+9)) - date.fromisoformat(baseline["planned_finish"])).days)
        self.assertIn("conditional_release", [r["code"] for r in result["warnings"]])
        sensitivity = self.request("POST", url, {**payload, "analyze_sensitivity":True})
        self.assertEqual(before, persisted())
        self.assertEqual(sensitivity["forecast_finish"], result["forecast_finish"])
        self.assertEqual(sensitivity["sensitivity"]["total_tests"], 2)

        # No silent movement of fixed actuals, even if a new link conflicts.
        link(d, b)
        conflict = self.request("POST", url, payload)
        self.assertIsNone(conflict["forecast_finish"])
        self.assertIn("actual_link_conflict", [i["code"] for i in conflict["issues"]])
        self.assertEqual(self.request("GET", baseline_url + "/1")["snapshot"], review["snapshot"])
        # A separate project cannot inject its cell or select another project's baseline.
        other = self.project("FCST-OTHER")["id"]
        foreign = self.task(other, "X", duration=1)
        self.request("POST", url, {"inputs": [{"task_id": foreign["id"], "remaining_days": 1}]}, 422)
        self.request("POST", f"/api/projects/{other}/schedule-forecast", {"baseline_version": 1}, 404)
        self.request("POST", url, {"inputs": [{"task_id": b["id"], "remaining_days": 0}]}, 422)
        self.request("POST", url, {"inputs": [{"task_id": b["id"]}, {"task_id": b["id"]}]}, 422)
        self.request("POST", url, {"data_date": day(0)}, 422)

    def test_forecast_actual_validation_and_scope(self):
        from datetime import datetime, timedelta, timezone
        from calendar_service import date_from_working_day_offset, count_working_days

        today = datetime.now(timezone.utc).date()
        ref = today - timedelta(days=12)
        day = lambda n: date_from_working_day_offset(ref, n).isoformat()
        floor = count_working_days(ref, today)
        pid = self.request("POST", "/api/projects", {"code": "FCST-DATA", "name": "Data", "start_date": ref.isoformat()})["id"]
        task = self.task(pid, "A", duration=2, progress=50)
        url = f"/api/projects/{pid}/schedule-forecast"
        def forecast(inputs=None, version=None):
            return self.request("POST", url, {"inputs": inputs or [], "baseline_version": version})
        self.assertIn("missing_actual_start", [r["code"] for r in forecast()["issues"]])
        friday = next(ref + timedelta(days=n) for n in range(7) if (ref + timedelta(days=n)).weekday() == 4)
        self.request("PUT", f"/api/tasks/{task['id']}", {"actual_start": friday.isoformat()})
        self.assertIn("actual_working_boundary", [r["code"] for r in forecast()["issues"]])
        self.request("PUT", f"/api/tasks/{task['id']}", {"actual_start": day(floor+1)})
        self.assertIn("future_actual", [r["code"] for r in forecast()["issues"]])
        self.request("PUT", f"/api/tasks/{task['id']}", {"actual_start": day(0), "status": "completed", "progress": 100})
        self.assertIn("missing_actual_finish", [r["code"] for r in forecast()["issues"]])
        self.request("PUT", f"/api/tasks/{task['id']}", {"actual_finish": day(1)})
        result = forecast()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["forecast_finish"], day(1))  # never moves completed project to today
        self.assertIsNone(result["activities"][0]["critical"])
        self.assertIn("completed_override", [r["code"] for r in forecast([{"task_id": task["id"], "remaining_days": 1}])["issues"]])
        base = f"/api/projects/{pid}/schedule-baselines"
        review = self.request("GET", base + "/preview?source=network")
        self.request("POST", base, {"source": "network", "title": "V1", "reason": "Test",
            "expected_digest": review["digest"], "expected_latest_version": 0}, 201)
        new = self.task(pid, "NEW", duration=2, status="on_hold")
        self.assertIn("release_required", [r["code"] for r in forecast(version=1)["issues"]])
        self.assertIn("release_not_future", [r["code"] for r in forecast([{"task_id": new["id"], "not_before": today.isoformat()}], 1)["issues"]])
        result = forecast([{"task_id": new["id"], "not_before": day(floor)}], 1)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["forecast_finish"], day(floor+1))
        self.assertIsNone(result["finish_variance_days"])
        self.assertIn("baseline_scope_changed", [r["code"] for r in result["warnings"]])
        self.request("PUT", f"/api/projects/{pid}", {"code": "FCST-DATA", "name": "Data", "start_date": ref.isoformat(), "status": "on_hold"})
        release_input = [{"task_id": new["id"], "not_before": day(floor)}]
        self.assertIn("project_release_required", [r["code"] for r in forecast(release_input)["issues"]])
        held = self.request("POST", url, {"inputs": release_input, "project_not_before": day(floor+4)})
        self.assertEqual(held["forecast_finish"], day(floor+5))
        self.assertIn("project_conditional_release", [r["code"] for r in held["warnings"]])

        qty = self.task(pid, "Q", duration=4, progress_type="quantity")
        self.request("POST", "/api/task-quantities", {"task_id": qty["id"], "unit": "m3",
            "original_quantity": 100, "planned_quantity": 100, "actual_quantity": 25})
        self.assertIn("missing_actual_start", [r["code"] for r in forecast()["issues"]])
        self.request("PUT", f"/api/tasks/{qty['id']}", {"actual_start": day(1)})
        self.assertIn("remaining_required", [r["code"] for r in forecast()["issues"]])

    def test_forecast_against_exhaustive_mixed_actual_networks(self):
        from datetime import date
        from itertools import product
        from random import Random
        from types import SimpleNamespace as NS
        from calendar_service import date_from_working_day_offset, working_day_offset_from_date
        from forecast_service import calculate_forecast

        ref = date(2026, 1, 3)  # Saturday
        day = lambda n: date_from_working_day_offset(ref, n)
        day_index = lambda d: working_day_offset_from_date(ref, d)
        rng = Random(3145)
        for _ in range(100):
            states = [rng.choice(("complete", "in_progress", "not_started")) for _ in range(3)]
            durations = [rng.randint(1, 3) for _ in range(3)]
            releases = [rng.randint(4, 6) for _ in range(3)]
            inputs, tasks = {}, []
            for i, state in enumerate(states):
                task = NS(id=i+1, parent_task_id=None, code=str(i), name=str(i), duration=durations[i],
                          planned_start=None, planned_finish=None,
                          actual_start=day(0) if state != "not_started" else None,
                          actual_finish=day(1) if state == "complete" else None,
                          progress_type="manual", progress=100 if state == "complete" else 0,
                          status="completed" if state == "complete" else "not_started")
                tasks.append(task)
                if state != "complete":
                    inputs[i+1] = NS(remaining_days=durations[i], not_before=day(releases[i]))
            links = []
            for p, s in [(0,1), (0,2), (1,2)]:
                if rng.random() < .85:
                    links.append(NS(id=len(links)+1, predecessor_task_id=p+1,
                                    successor_task_id=s+1, dependency_type=rng.choice(("FS","SS","FF","SF")),
                                    lag_days=rng.randint(0, 2)))
            cells = NS(result=lambda task: NS(progress=task.progress), quantities={})
            result = calculate_forecast(NS(start_date=ref, status="active"), tasks, links, cells, {}, inputs, day(3))
            options = [[0] if state == "complete" else range(releases[i], 20)
                       for i, state in enumerate(states)]
            solutions = []
            for work in product(*options):
                starts = [work[i] if state == "not_started" else 0 for i,state in enumerate(states)]
                finishes = [2 if state == "complete" else work[i] + durations[i] for i,state in enumerate(states)]
                if all((starts if link.dependency_type[1]=="S" else finishes)[link.successor_task_id-1] >=
                       (starts if link.dependency_type[0]=="S" else finishes)[link.predecessor_task_id-1] + link.lag_days
                       for link in links):
                    solutions.append((max(finishes), work))
            if not solutions:
                self.assertEqual(result["status"], "blocked", result)
                self.assertIn("actual_link_conflict", [r["code"] for r in result["issues"]])
                continue
            horizon = min(h for h, work in solutions)
            optimum = [w for h,w in solutions if h == horizon]
            self.assertEqual(result["status"], "ready", result)
            self.assertEqual(day_index(result["forecast_finish"]), horizon-1)
            for i, row in enumerate(result["activities"]):
                if states[i] == "complete":
                    self.assertIsNone(row["total_float"])
                else:
                    earliest = min(w[i] for w in optimum)
                    latest = max(w[i] for w in optimum)
                    self.assertEqual(day_index(row["work_start"]), earliest)
                    self.assertEqual(row["total_float"], latest-earliest)



if __name__ == "__main__":
    unittest.main(verbosity=2)
