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
        os.environ["IPMCS_DB_PATH"] = str(Path(temp.name) / "ipmcs.db")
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
                if not keys or not path.startswith("/api/") or path.startswith("/api/user-management/"):
                    continue
                # The personal-demo route uses an opaque instance identifier,
                # not a project ID. Its real cross-account instance test lives
                # in test_personal_demo; also check unknown IDs here.
                params = dict(foreign, instance_id="f" * 32)
                self.assertTrue(all(k in params for k in keys),(path,keys))
                url=path.format(**params)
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

    def test_project_permissions_and_administration(self):
        admin=self.admin
        root="/api/user-management"
        secret="synthetic-panel-password"
        clients={}
        ids={}
        for name in ("panel-manager","panel-editor","panel-viewer","panel-other"):
            row=self.request(admin,"POST",root+"/accounts",{"username":name,"display_name":name,"password":secret},201)
            ids[name]=row["id"]
            self.assertEqual(row["role"],"member")
            self.assertNotIn("password_hash",row)
            client=self.Client(self.app)
            self.addCleanup(client.close)
            self.request(client,"POST","/api/auth/login",{"username":name,"password":secret})
            clients[name]=client
        mgr,editor,viewer,other=(clients[name] for name in ids)
        bad=self.request(admin,"POST",root+"/accounts",{"username":"bad","password":"DO_NOT_ECHO_PASSWORD"},422)
        self.assertNotIn("DO_NOT_ECHO_PASSWORD",str(bad))
        self.request(admin,"POST",root+"/accounts",{"username":"bad","display_name":"Bad","password":secret,"role":"administrator"},422)
        self.request(admin,"POST",root+"/accounts",{"username":"panel-editor","display_name":"Dup","password":secret},409)
        users=self.request(admin,"GET",root+"/accounts")
        self.assertTrue(all(set(u)=={"id","username","display_name","role","is_active"} for u in users))
        admin_id=next(u["id"] for u in users if u["role"]=="administrator")
        self.request(admin,"PUT",root+f"/accounts/{admin_id}/active",{"is_active":False},403)
        self.request(admin,"PUT",root+f"/accounts/{admin_id}/password",{"password":secret},403)

        a=self.fixture(admin,"PANEL-A")
        b=self.fixture(admin,"PANEL-B")
        pid=a["project_id"]
        url=f"/api/projects/{pid}"
        access=root+f"/projects/{pid}/members"
        foreign=root+f"/projects/{b['project_id']}/members"
        def grant(actor,name,role,status=200,path=access):
            return self.request(actor,"PUT",path,{"username":name,"access_level":role},status)
        grant(admin,"panel-manager","manager")
        grant(admin,"panel-editor","editor")
        grant(admin,"panel-viewer","viewer")
        grant(admin,"panel-other","manager",path=foreign)
        for client,level in ((mgr,"manager"),(editor,"editor"),(viewer,"viewer")):
            projects=self.request(client,"GET","/api/projects")
            self.assertEqual([(r["id"],r["access_level"]) for r in projects],[(pid,level)])
            self.request(client,"GET",url+"/wbs")
            self.request(client,"GET",root+"/accounts",status=403)
            self.request(client,"POST",root+"/accounts",{"username":"bad","display_name":"Bad","password":secret},403)
            self.request(client,"PUT",root+f"/accounts/{ids['panel-other']}/active",{"is_active":False},403)
            self.request(client,"PUT",root+f"/accounts/{ids['panel-other']}/password",{"password":secret},403)
            self.request(client,"GET",foreign,status=404)
            self.request(client,"GET",f"/api/projects/{b['project_id']}/wbs",status=404)

        # Reports and exact-snapshot Excel downloads must use the same
        # project scope guard, including viewer read permissions.
        report_url = url + "/management-report"
        report = self.request(viewer, "GET", report_url)
        export_url = report_url + "/excel?expected_digest=" + report["digest"]
        result = viewer.get(export_url)
        self.assertEqual(result.status_code, 200)
        self.assertIn("spreadsheetml", result.headers["content-type"])
        self.assertEqual(other.get(export_url).status_code, 404)
        self.assertEqual(other.get(report_url).status_code, 404)
        self.assertEqual(self.request(mgr,"GET",access)["grantable"],["editor","viewer"])
        self.request(viewer,"GET",access,status=403)
        self.request(editor,"GET",access,status=403)
        grant(editor,"panel-other","viewer",403)
        grant(viewer,"panel-other","viewer",403)
        grant(mgr,"panel-other","manager",403)
        grant(mgr,"panel-other","member",403)
        grant(mgr,"panel-manager","viewer",403)
        grant(mgr,"admin","viewer",404)
        self.request(mgr,"DELETE",access+f"/{ids['panel-manager']}",status=403)
        grant(other,"panel-editor","viewer",404)
        # Managers may independently operate multiple assigned projects,
        # but assignment to A only must not grant B.
        grant(mgr,"panel-other","viewer")
        self.assertEqual({p["id"] for p in self.request(other,"GET","/api/projects")},{pid,b["project_id"]})
        self.request(mgr,"DELETE",access+f"/{ids['panel-other']}")
        self.assertEqual([p["id"] for p in self.request(other,"GET","/api/projects")],[b["project_id"]])

        # Verify every existing ID-scoped write operation refuses the viewer,
        # even when its IDs belong to a project the viewer can read.
        denied=0
        for path, methods in self.app.openapi()["paths"].items():
            keys=re.findall(r"\{([^}]+)\}",path)
            if not keys or path.startswith(root) or path.endswith("/schedule-forecast"):
                continue
            if not all(key in a for key in keys):continue
            for method in methods:
                if method in {"post","put","delete","patch"}:
                    self.request(viewer,method.upper(),path.format(**a),{} if method!="delete" else None,403)
                    denied+=1
        self.assertGreaterEqual(denied,15)
        print(f"Viewer write routes denied: {denied}")
        for path,body in (
            ("/api/tasks",{"project_id":pid,"code":"NO","name":"NO"}),
            ("/api/task-dependencies",{"predecessor_task_id":a["other_task_id"],"successor_task_id":a["task_id"]}),
            ("/api/task-quantities",{"task_id":a["task_id"],"unit":"m","original_quantity":1,"planned_quantity":1}),
        ):
            self.request(viewer,"POST",path,body,403)
        self.request(viewer,"POST",url+"/schedule-forecast",{})
        self.request(editor,"PUT",f"/api/tasks/{a['other_task_id']}",{"notes":"Editor wrote"})
        self.request(editor,"POST",url+"/schedule-baselines",{},403)
        self.request(editor,"POST",url+"/cost-budgets",{},403)
        self.request(mgr,"DELETE",url,status=403)
        # Manager acceptance succeeds with a freshly changed plan.
        self.request(mgr,"PUT",f"/api/tasks/{a['task_id']}",{"duration":4})
        review=self.request(mgr,"GET",url+"/schedule-baselines/preview")
        self.assertEqual(review["status"],"ready")
        self.request(mgr,"POST",url+"/schedule-baselines",{"source":"recorded","title":"Manager revised",
            "reason":"Approved","expected_digest":review["digest"],"expected_latest_version":1},201)
        self.request(mgr,"PUT",url+f"/resources/plans/{a['plan_id']}",{"quantity":"11","rate":"100"})
        review=self.request(mgr,"GET",url+"/cost-budgets/preview")
        self.request(mgr,"POST",url+"/cost-budgets",{"title":"Manager budget","reason":"Approved",
            "expected_digest":review["digest"],"expected_latest_version":1,"allow_partial":True},201)

        # Downgrades and revocation immediately change the same live session.
        grant(mgr,"panel-editor","viewer")
        self.request(editor,"PUT",f"/api/tasks/{a['other_task_id']}",{"notes":"Denied"},403)
        self.request(mgr,"DELETE",access+f"/{ids['panel-editor']}")
        self.request(editor,"GET",url+"/wbs",status=404)
        grant(admin,"panel-editor","editor")
        self.request(admin,"PUT",root+f"/accounts/{ids['panel-editor']}/active",{"is_active":False})
        self.request(editor,"GET","/api/projects",status=401)
        self.request(editor,"POST","/api/auth/login",{"username":"panel-editor","password":secret},401)
        grant(admin,"panel-editor","viewer",404)
        self.request(admin,"PUT",root+f"/accounts/{ids['panel-editor']}/active",{"is_active":True})
        self.request(editor,"GET","/api/projects",status=401)
        self.request(editor,"POST","/api/auth/login",{"username":"panel-editor","password":secret})
        self.assertEqual(self.request(editor,"GET","/api/projects")[0]["access_level"],"editor")
        self.request(admin,"PUT",root+f"/accounts/{ids['panel-editor']}/password",{"password":"new-synthetic-panel"})
        self.request(editor,"GET","/api/projects",status=401)
        self.request(editor,"POST","/api/auth/login",{"username":"panel-editor","password":"new-synthetic-panel"})
        self.assertEqual(self.request(editor,"GET","/api/projects")[0]["access_level"],"editor")
        # Existing owner/admin cannot be delegated away via management.
        owner=next(m for m in self.request(admin,"GET",access)["members"] if m["access_level"]=="owner")
        self.request(admin,"DELETE",access+f"/{owner['id']}",status=403)

    def test_user_account_details_admin_controls_and_audit(self):
        from manage_users import change_membership
        root="/api/user-management"
        admin=self.admin
        secret="account-control-password"
        target="account-controls"
        user=self.request(admin,"POST",root+"/accounts",{"username":target,"display_name":"Original","password":secret},201)
        uid=user["id"]
        account=root+f"/accounts/{uid}"
        client=self.Client(self.app)
        outsider=self.Client(self.app)
        self.addCleanup(client.close);self.addCleanup(outsider.close)
        self.create("account-outsider","Outside",secret)
        self.request(client,"POST","/api/auth/login",{"username":target,"password":secret})
        self.request(outsider,"POST","/api/auth/login",{"username":"account-outsider","password":secret})
        p=self.request(admin,"POST","/api/projects",{"code":"ACCOUNT-CONTROLS","name":"Account management test"})
        au=root+f"/projects/{p['id']}/members"
        self.request(admin,"PUT",au,{"username":target,"access_level":"editor"})
        details=self.request(admin,"GET",account)
        self.assertTrue(details["has_active_session"])
        self.assertEqual(details["memberships"],[{"project_id":p["id"],"code":p["code"],"name":p["name"],"access_level":"editor"}])
        self.assertNotIn("password_hash",details)
        self.assertNotIn("token_hash",details)
        for actor in (client,outsider):
            for method,path,body in (("GET",account,None),("PUT",account+"/profile",{"display_name":"Forged"}),
                                      ("POST",account+"/unlock",None),("POST",account+"/revoke-session",None),
                                      ("GET",root+"/audit",None)):
                self.request(actor,method,path,body,403)
        self.request(admin,"PUT",account+"/profile",{"display_name":"نام جدید"})
        self.assertEqual(self.request(client,"GET","/api/auth/me")["display_name"],"نام جدید")
        self.request(admin,"PUT",au,{"username":target,"access_level":"manager"})
        # The manager cannot assign another manager or access account administration.
        self.request(client,"PUT",au,{"username":"account-outsider","access_level":"manager"},403)
        self.request(client,"PUT",au,{"username":"account-outsider","access_level":"viewer"})
        self.assertEqual(self.request(outsider,"GET","/api/projects")[0]["access_level"],"viewer")
        self.request(admin,"POST",account+"/revoke-session")
        self.request(client,"GET","/api/auth/me",status=401)
        self.assertFalse(self.request(admin,"GET",account)["has_active_session"])
        self.request(outsider,"GET","/api/auth/me")
        for _ in range(5):
            self.request(client,"POST","/api/auth/login",{"username":target,"password":"wrong"},401)
        self.assertTrue(self.request(admin,"GET",account)["locked"])
        self.request(client,"POST","/api/auth/login",{"username":target,"password":secret},429)
        self.request(admin,"POST",account+"/unlock")
        self.assertFalse(self.request(admin,"GET",account)["locked"])
        self.request(client,"POST","/api/auth/login",{"username":target,"password":secret})
        self.request(admin,"PUT",account+"/active",{"is_active":False})
        self.assertFalse(self.request(admin,"GET",account)["is_active"])
        self.request(client,"GET","/api/projects",status=401)
        self.request(admin,"PUT",account+"/active",{"is_active":True})
        self.assertEqual(self.request(admin,"GET",account)["memberships"][0]["access_level"],"manager")
        self.request(admin,"DELETE",au+f"/{uid}")
        self.assertEqual(self.request(admin,"GET",account)["memberships"],[])
        change_membership(target,p["code"],level="viewer")
        change_membership(target,p["code"],revoke=True)

        # Strict cursor paging, actor/target snapshots, user isolation and no secrets.
        page=self.request(admin,"GET",root+f"/audit?target={target}&limit=3")
        events=list(page["events"])
        while page["next_before_id"] is not None:
            page=self.request(admin,"GET",root+f"/audit?target={target}&limit=3&before_id={page['next_before_id']}")
            events.extend(page["events"])
        ids=[r["id"] for r in events]
        self.assertEqual(ids,sorted(set(ids),reverse=True))
        self.assertTrue(all(r["target"]==target for r in events))
        self.assertEqual({e["action"] for e in events},
            {"account_created","profile_changed","membership_granted","membership_changed","membership_revoked",
             "session_revoked","account_unlocked","account_disabled","account_activated"})
        changed=next(e for e in events if e["action"]=="membership_changed")
        self.assertEqual((changed["previous"],changed["current"],changed["project_code"]),("editor","manager",p["code"]))
        self.assertTrue(any(e["actor"]=="local CLI" for e in events))
        delegated=self.request(admin,"GET",root+"/audit?target=account-outsider")
        self.assertTrue(any(e["actor"]==target and e["action"]=="membership_granted" for e in delegated["events"]))
        self.assertNotIn(secret,str(events))
        self.assertNotIn("token_hash",str(events))
        self.request(admin,"GET",root+"/audit?limit=101",status=422)
        admin_id=next(u["id"] for u in self.request(admin,"GET",root+"/accounts") if u["role"]=="administrator")
        self.assertTrue(self.request(admin,"GET",root+f"/accounts/{admin_id}")["all_projects"])
        self.request(admin,"POST",root+f"/accounts/{admin_id}/revoke-session",status=403)
        self.request(admin,"PUT",root+f"/accounts/{admin_id}/profile",{"display_name":"No"},403)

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
