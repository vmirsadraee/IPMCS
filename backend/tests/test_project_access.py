"""Access isolation tests. Runs against a fresh, disposable SQLite database."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path


class ProjectAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        backend = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(backend))
        original = Path.cwd()
        temp = tempfile.TemporaryDirectory(prefix="ipmcs_access_test_")
        cls.addClassCleanup(temp.cleanup)
        cls.addClassCleanup(os.chdir, original)
        os.chdir(temp.name)
        from main import app
        from database import engine, SessionLocal
        from auth_routes import create_account
        from fastapi.testclient import TestClient
        assert Path(engine.url.database).resolve().parent == Path(temp.name).resolve()
        cls.addClassCleanup(engine.dispose)
        cls.app, cls.Client, cls.Session = app, TestClient, SessionLocal
        cls.create = staticmethod(create_account)
        for username, role in (("alice","member"),("bob","member"),("admin","administrator")):
            create_account(username, username, "synthetic-testing-secret", role=role)
        cls.alice, cls.bob, cls.admin = [TestClient(app) for _ in range(3)]
        for client, user in ((cls.alice,"alice"),(cls.bob,"bob"),(cls.admin,"admin")):
            cls.addClassCleanup(client.close)
            response = client.post("/api/auth/login",json={"username":user,"password":"synthetic-testing-secret"})
            assert response.status_code == 200,response.text

    def request(self, client, method, path, body=None, status=200):
        response = client.request(method,path,**({"json":body} if body is not None else {}))
        self.assertEqual(response.status_code,status,(method,path,response.text))
        return response.json()

    def fixture(self, client, code, wizard=False):
        from datetime import datetime, timezone
        req=lambda method,path,body=None,status=200:self.request(client,method,path,body,status)
        project={"code":code,"name":code,"start_date":"2026-01-03"}
        first={"code":"A","name":code+" PRIVATE A",
               "weight":50,"duration":2,"planned_start":"2026-01-03","progress":20}
        second={"code":"B","name":code+" PRIVATE B",
                "weight":50,"duration":2,"planned_start":"2026-01-06","progress_type":"quantity"}
        if wizard:
            p=req("POST","/api/projects/setup",{"project":project,"main_operations":[first,second]})
            tasks={t["code"]:t for t in req("GET","/api/tasks") if t["project_id"]==p["id"]}
            a,b=tasks["A"],tasks["B"]
        else:
            p=req("POST","/api/projects",project)
            a=req("POST","/api/tasks",{"project_id":p["id"],**first})
            b=req("POST","/api/tasks",{"project_id":p["id"],**second})
        pid=p["id"]
        self.assertIn(p["access_level"],{"owner","administrator"})
        tid=b["id"]
        dep=req("POST","/api/task-dependencies",{"predecessor_task_id":a["id"],"successor_task_id":tid,"dependency_type":"FS"})
        q=req("POST","/api/task-quantities",{"task_id":tid,"unit":"m3","original_quantity":100,"planned_quantity":100,"actual_quantity":10})
        report=req("POST",f"/api/tasks/{tid}/execution-reports",{"task_id":tid,"report_date":"2026-01-06","period_quantity":15},201)
        constraint=req("POST",f"/api/tasks/{tid}/execution-constraints",{"description":code+" private constraint"},201)
        res=f"/api/projects/{pid}/resources"
        req("PUT",res+"/settings",{"currency":"IRR"})
        r=req("POST",res+"/catalog",{"code":"MAT","name":code+" material","category":"material","unit":"t"},201)
        plan=req("POST",res+"/plans",{"task_id":tid,"resource_id":r["id"],"quantity":"10","rate":"100"},201)
        usage=req("POST",res+f"/plans/{plan['id']}/usage",{"usage_date":datetime.now(timezone.utc).date().isoformat(),
                  "reference":"PRIVATE","quantity":"1","rate":"100"},201)
        budget=f"/api/projects/{pid}/cost-budgets"
        review=req("GET",budget+"/preview")
        req("POST",budget,{"title":"Approved","reason":"Test","expected_digest":review["digest"],
                            "expected_latest_version":0,"allow_partial":True},201)
        baseline=f"/api/projects/{pid}/schedule-baselines"
        review=req("GET",baseline+"/preview")
        self.assertEqual(review["status"],"ready",review)
        req("POST",baseline,{"source":"recorded","title":"Original","reason":"Test",
            "expected_digest":review["digest"],"expected_latest_version":0},201)
        curve=req("GET",baseline+"/1/progress-curve")
        obs=req("POST",baseline+"/1/progress-observations",{"expected_digest":curve["review_digest"],"note":"Private"},201)
        return {"project_id":pid,"task_id":tid,"other_task_id":a["id"],"quantity_id":q["id"],
                "task_quantity_id":q["id"],"report_id":report["id"],"constraint_id":constraint["id"],
                "dependency_id":dep["id"],"resource_id":r["id"],"plan_id":plan["id"],
                "usage_id":usage["id"],"observation_id":obs["id"],"version":1}

    def test_isolation_all_routes_and_shared_access(self):
        from manage_users import change_membership
        from models import ProjectMembership
        from sqlalchemy import select
        # Both members start with empty workspaces; a legacy/admin project is invisible.
        for client in (self.alice,self.bob):
            self.assertEqual(self.request(client,"GET","/api/projects"),[])
        legacy=self.request(self.admin,"POST","/api/projects",{"code":"LEGACY","name":"Admin only"})
        a=self.fixture(self.alice,"ACCESS-A")
        b=self.fixture(self.bob,"ACCESS-B",wizard=True)
        for client, own in ((self.alice,a),(self.bob,b)):
            self.assertEqual([p["id"] for p in self.request(client,"GET","/api/projects")],[own["project_id"]])
            self.assertEqual({t["id"] for t in self.request(client,"GET","/api/tasks")},{own["task_id"],own["other_task_id"]})
            self.assertEqual([q["id"] for q in self.request(client,"GET","/api/task-quantities")],[own["quantity_id"]])
            self.assertEqual(self.request(client,"GET","/api/dashboard/summary")["total_projects"],1)
        self.assertEqual(self.request(self.admin,"GET","/api/dashboard/summary")["total_projects"],3)
        self.assertEqual(len(self.request(self.admin,"GET","/api/tasks")),4)
        self.request(self.alice,"GET",f"/api/projects/{legacy['id']}/wbs",status=404)
        # Test both directions against every registered ID-scoped route, including mutations.
        checked=0
        for client, foreign in ((self.alice,b),(self.bob,a)):
            for path, methods in self.app.openapi()["paths"].items():
                keys=re.findall(r"\{([^}]+)\}",path)
                if not keys or not path.startswith("/api/"):
                    continue
                self.assertTrue(all(k in foreign for k in keys),(path,keys))
                url=path.format(**foreign)
                for method in methods:
                    if method not in {"get","post","put","delete","patch"}:
                        continue
                    data={} if method in {"post","put","patch"} else None
                    denied=self.request(client,method.upper(),url,data,404)
                    self.assertEqual(denied,{"detail":"Record not found."},(method,url))
                    checked+=1
        self.assertGreaterEqual(checked,80)
        print(f"Cross-account direct route checks: {checked}")
        # Body-only IDs and a forged parent on an accessible task.
        req=lambda method,path,body=None,status=200:self.request(self.alice,method,path,body,status)
        req("POST","/api/tasks",{"project_id":b["project_id"],"code":"X","name":"X"},404)
        req("POST","/api/tasks",{"project_id":a["project_id"],"parent_task_id":b["task_id"],"code":"X","name":"X"},404)
        req("PUT",f"/api/tasks/{a['task_id']}",{"parent_task_id":b["task_id"]},404)
        req("POST","/api/task-quantities",{"task_id":b["task_id"],"unit":"m3","original_quantity":1,"planned_quantity":1},404)
        for left,right in ((a,b),(b,a)):
            req("POST","/api/task-dependencies",{"predecessor_task_id":left["task_id"],"successor_task_id":right["task_id"]},404)
        # IDs substituted in an accessible project URL must still be rejected.
        res=f"/api/projects/{a['project_id']}/resources"
        catalog={"code":"X","name":"X","category":"material","unit":"t"}
        req("PUT",res+f"/catalog/{b['resource_id']}",catalog,404)
        req("DELETE",res+f"/catalog/{b['resource_id']}",status=404)
        req("PUT",res+f"/plans/{b['plan_id']}",{"quantity":"2","rate":"5"},404)
        req("GET",res+f"/plans/{b['plan_id']}/usage",status=404)
        req("DELETE",res+f"/plans/{b['plan_id']}",status=404)
        req("POST",res+f"/usage/{b['usage_id']}/void",{"reason":"forged"},404)
        req("POST",res+"/plans",{"task_id":a["task_id"],"resource_id":b["resource_id"],"quantity":"1","rate":"1"},404)
        req("POST",res+"/plans",{"task_id":b["task_id"],"resource_id":a["resource_id"],"quantity":"1","rate":"1"},404)
        req("GET",f"/api/projects/{a['project_id']}/schedule-baselines/1/progress-observations/{b['observation_id']}",status=404)
        # Explicit sharing, in-place revocation, and owner-only whole-project deletion.
        with self.assertRaises(ValueError):change_membership("alice","ACCESS-A",revoke=True)
        change_membership("alice","ACCESS-B")
        levels={p["code"]:p["access_level"] for p in req("GET","/api/projects")}
        self.assertEqual(levels,{"ACCESS-A":"owner","ACCESS-B":"member"})
        self.assertEqual(len(req("GET","/api/tasks")),4)
        req("PUT",f"/api/tasks/{b['other_task_id']}",{"notes":"Shared edit"})
        req("DELETE",f"/api/projects/{b['project_id']}",status=403)
        change_membership("alice","ACCESS-B",revoke=True)
        req("GET",f"/api/projects/{b['project_id']}/wbs",status=404)
        self.assertEqual(len(req("GET","/api/tasks")),2)
        self.assertEqual(len(self.request(self.bob,"GET","/api/projects")),1)
        disposable=req("POST","/api/projects",{"code":"DELETE-OWN","name":"Own"})
        change_membership("bob","DELETE-OWN")
        req("DELETE",f"/api/projects/{disposable['id']}")
        with self.Session() as db:
            self.assertFalse(db.scalars(select(ProjectMembership).where(ProjectMembership.project_id==disposable["id"])).all())

    def test_same_user_session_rotation_and_reset_preserve_role(self):
        self.create("session-test","Session Test","synthetic-testing-secret")
        clients=[self.Client(self.app) for _ in range(3)]
        for client in clients:self.addCleanup(client.close)
        first,second,other=clients
        credentials={"username":"session-test","password":"synthetic-testing-secret"}
        self.assertEqual(self.request(first,"POST","/api/auth/login",credentials)["role"],"member")
        self.create("session-other","Other","synthetic-testing-secret")
        self.request(other,"POST","/api/auth/login",{"username":"session-other","password":"synthetic-testing-secret"})
        self.request(second,"POST","/api/auth/login",credentials)
        # Simulate a stale tab carrying another user's newly installed cookie.
        # The account hint cannot grant access, but prevents accidental cross-account edits.
        for method,path in (("GET","/api/projects"),("POST","/api/projects"),("POST","/api/auth/logout")):
            response=other.request(method,path,headers={"X-IPMCS-Account":"session-test"},
                                   json={"code":"STALE","name":"Stale"} if method=="POST" else None)
            self.assertEqual(response.status_code,401,(method,path,response.text))
        self.request(other,"GET","/api/auth/me")
        self.request(first,"GET","/api/auth/me",status=401)
        self.request(first,"POST","/api/auth/logout")
        self.request(second,"GET","/api/auth/me")
        self.request(other,"GET","/api/auth/me")
        self.create("session-test","Session Test","new-synthetic-password",reset=True,role="administrator")
        self.request(second,"GET","/api/auth/me",status=401)
        self.assertEqual(self.request(second,"POST","/api/auth/login",
                     {**credentials,"password":"new-synthetic-password"})["role"],"member")
        self.request(other,"GET","/api/auth/me")


if __name__=="__main__":
    unittest.main(verbosity=2)
