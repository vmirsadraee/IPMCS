"""One real migrated DB: cellular lifecycle, ledger, isolation and recovery.

Run standalone. All database files, including WAL snapshots, are temporary.
"""
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "synthetic-release-secret"


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "database" in sys.modules or "main" in sys.modules:
            raise RuntimeError("Run as a standalone process.")
        cls.temp = tempfile.TemporaryDirectory(prefix="ipmcs_release_")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.live = cls.folder / "active # test.db"
        cls.backup = cls.folder / "snapshot.db"
        cls.recovery = cls.folder / "recovery.db"
        os.environ["IPMCS_DB_PATH"] = str(cls.live)
        # Execute from a deliberately unrelated directory.
        sys.path.insert(0, str(BACKEND))
        cls.addClassCleanup(sys.path.remove, str(BACKEND))
        original = Path.cwd()
        cls.addClassCleanup(os.chdir, original)
        os.chdir(cls.folder)
        result = cls.cli("--database", cls.live, "init")
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        from database import engine
        cls.addClassCleanup(engine.dispose)
        if Path(engine.url.database).resolve() != cls.live:
            raise RuntimeError("Database isolation failed.")
        from main import app
        from fastapi.testclient import TestClient
        from auth_routes import create_account
        for username, role in (("release-owner", "member"), ("release-reader", "member"),
                               ("release-admin", "administrator")):
            create_account(username, username, SECRET, role=role)
        cls.owner, cls.reader, cls.admin = [TestClient(app) for _ in range(3)]
        for client, user in ((cls.owner,"release-owner"), (cls.reader,"release-reader"),
                             (cls.admin,"release-admin")):
            cls.addClassCleanup(client.close)
            response = client.post("/api/auth/login",json={"username":user,"password":SECRET})
            if response.status_code != 200:
                raise RuntimeError(f"Login failed: {response.status_code}")

    @classmethod
    def cli(cls, *args):
        return subprocess.run([sys.executable, str(BACKEND/"database_admin.py"), *map(str,args)],
                              cwd=cls.folder, text=True, capture_output=True, timeout=60)

    def cli_ok(self, *args):
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, (args, result.stdout, result.stderr))
        return result.stdout

    def request(self, method, path, body=None, status=200, client=None):
        response = (client or self.owner).request(method,path,**({"json":body} if body is not None else {}))
        self.assertEqual(response.status_code,status,(method,path,response.text[:1000]))
        return response.json()

    def test_01_migrated_project_and_verified_recovery(self):
        from calendar_service import date_from_working_day_offset, count_working_days
        from manage_users import change_membership
        from openpyxl import load_workbook
        today = datetime.now(timezone.utc).date()
        ref = today-timedelta(days=30)
        day = lambda n: date_from_working_day_offset(ref,n).isoformat()
        project = self.request("POST","/api/projects",{"code":"RELEASE-DEMO","name":"مخزن آزمایشی",
                                                      "start_date":ref.isoformat()})
        pid = project["id"]
        base = f"/api/projects/{pid}"
        def task(code,name,**fields):
            return self.request("POST","/api/tasks",{"project_id":pid,"code":code,"name":name,**fields})
        root=task("01","ساخت مخزن",weight=100)
        sub=task("01.1","فونداسیون",parent_task_id=root["id"],weight=100)
        a=task("01.1.1","بتن مگر",parent_task_id=sub["id"],weight=40,planned_start=day(0),duration=2)
        b=task("01.1.2","آرماتوربندی",parent_task_id=sub["id"],weight=60,planned_start=day(2),duration=5,
               progress_type="quantity")
        self.request("POST","/api/task-dependencies",{"predecessor_task_id":a["id"],
                     "successor_task_id":b["id"],"dependency_type":"FS","lag_days":0})
        self.assertEqual(self.request("GET",base+"/network-schedule")["status"],"ready")
        timeline=base+"/schedule-baselines"
        review=self.request("GET",timeline+"/preview")
        self.assertEqual(review["status"],"ready",review)
        baseline=self.request("POST",timeline,{"source":"recorded","title":"Initial","reason":"Acceptance",
                     "expected_digest":review["digest"],"expected_latest_version":0},201)
        res=base+"/resources"
        self.request("PUT",res+"/settings",{"currency":"IRR"})
        r=self.request("POST",res+"/catalog",{"code":"MAT","name":"مصالح","unit":"t","category":"material"},201)
        pa=self.request("POST",res+"/plans",{"task_id":a["id"],"resource_id":r["id"],"quantity":"10","rate":"100"},201)
        pb=self.request("POST",res+"/plans",{"task_id":b["id"],"resource_id":r["id"],"quantity":"100","rate":"20"},201)
        budgets=base+"/cost-budgets"
        budget_review=self.request("GET",budgets+"/preview")
        self.request("POST",budgets,{"title":"Approved","reason":"Acceptance",
                     "expected_digest":budget_review["digest"],"expected_latest_version":0},201)
        # Execution and plan changes occur after acceptance of both versions.
        self.request("PUT",f"/api/tasks/{a['id']}",{"status":"completed","progress":100,
                    "actual_start":day(0),"actual_finish":day(1)})
        self.request("PUT",f"/api/tasks/{b['id']}",{"status":"in_progress","actual_start":day(2),"duration":7})
        self.request("POST","/api/task-quantities",{"task_id":b["id"],"unit":"t",
                    "original_quantity":100,"planned_quantity":100,"actual_quantity":0})
        self.request("POST",f"/api/tasks/{b['id']}/execution-reports",
                     {"task_id":b["id"],"report_date":today.isoformat(),"period_quantity":40},201)
        self.request("PUT",res+f"/plans/{pb['id']}",{"quantity":"100","rate":"22"})
        for plan,quantity,rate in ((pa,"10","100"),(pb,"40","25")):
            self.request("POST",res+f"/plans/{plan['id']}/usage",{"usage_date":today.isoformat(),
                         "reference":f"REC-{plan['id']}","quantity":quantity,"rate":rate},201)
        self.assertEqual(self.request("GET",base+"/progress")["progress"],64)
        curve=self.request("GET",timeline+"/1/progress-curve")
        self.assertEqual(curve["actual_today"],64)
        self.request("POST",timeline+"/1/progress-observations",
                     {"expected_digest":curve["review_digest"],"note":"Verified measurement"},201)
        forecast_url=base+"/schedule-forecast"
        self.assertEqual(self.request("POST",forecast_url,{"baseline_version":1})["status"],"blocked")
        forecast=self.request("POST",forecast_url,{"baseline_version":1,
                     "inputs":[{"task_id":b["id"],"remaining_days":3}]})
        self.assertEqual(forecast["status"],"ready",forecast)
        self.assertEqual(forecast["forecast_finish"],day(count_working_days(ref,date.fromisoformat(forecast["data_date"]))+2))
        self.assertEqual(self.request("GET",timeline+"/1")["snapshot"],review["snapshot"])
        report_url=base+"/management-report"
        report=self.request("GET",report_url)
        self.assertEqual(report["progress"]["percent"],64)
        self.assertEqual(report["variance"]["summary"]["net_gap_pp"],36)
        self.assertEqual(report["cost"]["planned_cost"],"3200.00")
        self.assertEqual(report["cost"]["actual_cost"],"2000.00")
        self.assertEqual(report["budget_comparison"]["summary"]["budget_cost"],"3000.00")
        self.assertEqual(report["budget_comparison"]["summary"]["plan_change"],"200.00")
        self.assertFalse(report["budget"]["partial"])
        self.assertEqual(report["schedule"]["planned_finish"],day(8))
        self.assertEqual(report["baseline"]["planned_finish"],baseline["planned_finish"])
        # Explicit viewer cannot see the project until granted, can read/export
        # but cannot edit; revocation affects the existing session immediately.
        self.request("GET",report_url,status=404,client=self.reader)
        change_membership("release-reader","RELEASE-DEMO",level="viewer")
        self.assertEqual(self.request("GET",report_url,client=self.reader),report)
        self.request("PUT",f"/api/tasks/{a['id']}",{"progress":50},403,client=self.reader)
        xlsx=self.reader.get(report_url+"/excel",params={"expected_digest":report["digest"]})
        self.assertEqual(xlsx.status_code,200)
        with BytesIO(xlsx.content) as stream:
            book=load_workbook(stream)
            self.assertIn("Frozen budget scope",book.sheetnames)
            self.assertEqual(book["Summary"]["B3"].value,"مخزن آزمایشی")
            book.close()
        change_membership("release-reader","RELEASE-DEMO",revoke=True)
        self.request("GET",report_url,status=404,client=self.reader)
        self.assertEqual(self.request("GET",report_url,client=self.admin),report)
        # Rehearse an online backup while an uncommitted write is present in
        # WAL mode. The snapshot contains committed rows only.
        with closing(sqlite3.connect(self.live,isolation_level=None)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0],"wal")
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("UPDATE projects SET name='uncommitted' WHERE id=?",(pid,))
            self.cli_ok("--database",self.live,"backup",self.backup)
            writer.execute("ROLLBACK")
        with closing(sqlite3.connect(self.backup)) as db:
            self.assertEqual(db.execute("SELECT name FROM projects WHERE id=?",(pid,)).fetchone()[0],
                             "مخزن آزمایشی")
            self.assertGreater(db.execute("SELECT count(*) FROM user_sessions").fetchone()[0],0)
        self.assertIn("Ready for this version: YES",self.cli_ok("--database",self.backup,"status"))
        original_backup=self.backup.read_bytes()
        # Edit the live file after capture. Recovery must reproduce the
        # captured data, not the change, and invalidate previous sessions.
        self.request("PUT",f"/api/tasks/{a['id']}",{"progress":80})
        self.assertEqual(self.request("GET",base+"/progress")["progress"],56)
        self.cli_ok("restore-copy",self.backup,self.recovery)
        self.assertEqual(self.backup.read_bytes(),original_backup)
        self.assertIn("Ready for this version: YES",self.cli_ok("--database",self.recovery,"status"))
        with closing(sqlite3.connect(self.recovery)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM user_sessions").fetchone()[0],0)
        # Launch the same application against the recovery in a new process.
        # It must reject a pre-recovery session and accept the user's login.
        payload={"path":report_url,"cookie":self.owner.cookies.get("ipmcs_session"),
                 "password":SECRET,"base":base,"timeline":timeline}
        code="""import json,sys
from main import app
from fastapi.testclient import TestClient
p=json.load(sys.stdin)
with TestClient(app) as c:
 c.cookies.set('ipmcs_session',p['cookie'])
 assert c.get('/api/auth/me').status_code==401
 c.cookies.clear()
 assert c.post('/api/auth/login',json={'username':'release-owner','password':p['password']}).status_code==200
 report=c.get(p['path'])
 assert report.status_code==200,report.text
 curve=c.get(p['timeline']+'/1/progress-curve')
 assert curve.status_code==200
 print(json.dumps({'report':report.json(),'curve':curve.json()}))
"""
        restored=subprocess.run([sys.executable,"-c",code],input=json.dumps(payload),
                               text=True,capture_output=True,timeout=60,cwd=self.folder,
                               env={**os.environ,"IPMCS_DB_PATH":str(self.recovery),
                                    "PYTHONPATH":str(BACKEND)})
        self.assertEqual(restored.returncode,0,restored.stderr)
        restored_data=json.loads(restored.stdout)
        restored_report=restored_data["report"]
        if restored_report["data_date"]==report["data_date"]:
            self.assertEqual(restored_report,report)
        else:
            # A run crossing UTC midnight can legitimately have a new digest.
            for key in ("project","progress","schedule","cost","budget","budget_comparison","wbs","baseline"):
                self.assertEqual(restored_report[key],report[key])
            self.assertEqual(restored_report["variance"]["summary"],report["variance"]["summary"])
        self.assertEqual(restored_data["curve"]["actual_today"],64)
        self.assertEqual(len(restored_data["curve"]["history"]),1)
        self.assertEqual(self.request("GET",base+"/progress")["progress"],56)

    def test_02_refuse_overwrite_wrong_path_and_corrupt_db(self):
        # A missing DB must never be silently created by the operational tool.
        missing=self.folder/"missing.db"
        for command in ("status","serve"):
            result=self.cli("--database",missing,command)
            self.assertNotEqual(result.returncode,0,result.stdout)
            self.assertFalse(missing.exists())
        # Existing destination and recovery files are never replaced.
        existing=self.folder/"existing-file.db"
        existing.write_bytes(b"do not replace")
        for args in (("--database",self.live,"init"),("--database",self.live,"backup",existing),
                     ("restore-copy",self.backup,self.live)):
            result=self.cli(*args)
            self.assertNotEqual(result.returncode,0,result.stdout)
            self.assertIn("Refusing to overwrite",result.stderr)
        self.assertEqual(existing.read_bytes(),b"do not replace")
        self.assertIn("Ready for this version: YES",self.cli_ok("--database",self.live,"status"))
        foreign=self.folder/"other.db"
        with closing(sqlite3.connect(foreign)) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
            db.commit()
        bad=self.folder/"must-not-publish.db"
        result=self.cli("--database",foreign,"backup",bad)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(bad.exists())
        corrupt=self.folder/"corrupt.db"
        corrupt.write_bytes(b"not sqlite")
        self.assertNotEqual(self.cli("--database",corrupt,"backup",bad).returncode,0)
        self.assertFalse(bad.exists())
        # Preserve readable legacy data with bad links for recovery work,
        # but never certify or activate such a copy as a ready database.
        invalid=self.folder/"legacy-invalid.db"
        with closing(sqlite3.connect(invalid)) as db:
            db.execute("CREATE TABLE projects(id INTEGER PRIMARY KEY)")
            db.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES projects(id))")
            db.execute("INSERT INTO tasks VALUES (1,999)")
            db.commit()
        preserved=self.folder/"legacy-preserved.db"
        output=self.cli_ok("--database",invalid,"backup",preserved)
        self.assertIn("Foreign-key violations: 1",output)
        self.assertIn("Ready for this version: NO",output)
        self.assertNotEqual(self.cli("restore-copy",preserved,bad).returncode,0)
        self.assertFalse(bad.exists())
        sidecar=Path(str(bad)+"-wal")
        sidecar.write_bytes(b"existing sidecar")
        self.assertNotEqual(self.cli("--database",self.live,"backup",bad).returncode,0)
        self.assertEqual(sidecar.read_bytes(),b"existing sidecar")
        self.assertFalse(bad.exists())
        # On filesystems that forbid hardlinks the exclusive-copy fallback
        # must preserve content and still reject any existing target.
        import errno
        from unittest.mock import patch
        from database_admin import publish
        stage=self.folder/"publish-stage"
        target=self.folder/"publish-target"
        stage.write_bytes(b"checked bytes")
        with patch("database_admin.os.link",side_effect=OSError(errno.EOPNOTSUPP,"unsupported")):
            publish(stage,target)
            self.assertEqual(target.read_bytes(),stage.read_bytes())
            with self.assertRaises(FileExistsError):
                publish(stage,target)
        self.assertFalse((self.folder/"ipmcs.db").exists())

    def test_03_legacy_cwd_and_explicit_path_are_distinct(self):
        # Compatibility: older external test/demo scripts using CWD still work.
        env={**os.environ,"PYTHONPATH":str(BACKEND)}
        env.pop("IPMCS_DB_PATH",None)
        code="from pathlib import Path; from database import engine; print(Path(engine.url.database).resolve())"
        result=subprocess.run([sys.executable,"-c",code],cwd=self.folder,env=env,
                              capture_output=True,text=True,check=True)
        self.assertEqual(Path(result.stdout.strip()),self.folder/"ipmcs.db")
        self.assertFalse((self.folder/"ipmcs.db").exists())
        env["IPMCS_DB_PATH"]="relative.db"
        result=subprocess.run([sys.executable,"-c",code],cwd=self.folder,env=env,
                              capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("must be an absolute",result.stderr)
        # The administrative command must not create a DB at a missing path.
        missing=self.folder/"missing-users.db"
        result=subprocess.run([sys.executable,str(BACKEND/"manage_users.py"),"list-users"],
                              cwd=self.folder,env={**env,"IPMCS_DB_PATH":str(missing)},
                              capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(missing.exists())
        result=subprocess.run([sys.executable,str(BACKEND/"manage_users.py"),"list-users"],
                              cwd=self.folder,env={**env,"IPMCS_DB_PATH":str(self.live)},
                              capture_output=True,text=True,check=True)
        self.assertIn(str(self.live),result.stdout)
        self.assertIn("release-owner",result.stdout)

    @unittest.skipUnless(os.name=="posix", "POSIX launcher replacement tested on Linux/WSL")
    def test_04_local_launcher_over_http(self):
        import socket
        import time
        import urllib.request
        from urllib.error import URLError
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        log=self.folder/"uvicorn-test.log"
        with log.open("w+",encoding="utf-8") as output:
            process=subprocess.Popen([sys.executable,str(BACKEND/"database_admin.py"),
                "--database",str(self.live),"serve","--port",str(port)],
                cwd=self.folder,stdout=output,stderr=subprocess.STDOUT)
            try:
                url=f"http://127.0.0.1:{port}/api"
                # Ignore HTTP proxy environment for this localhost-only test.
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                for _ in range(100):
                    if process.poll() is not None:
                        self.fail("Launcher exited early: "+log.read_text())
                    try:
                        with opener.open(url+"/health",timeout=1) as response:
                            self.assertEqual(json.load(response),{"status":"healthy"})
                            break
                    except (URLError,TimeoutError,ConnectionError):
                        time.sleep(.1)
                else:
                    self.fail("Local health endpoint unavailable: "+log.read_text())
                request=urllib.request.Request(url+"/auth/login",data=json.dumps(
                    {"username":"release-owner","password":SECRET}).encode(),
                    headers={"Content-Type":"application/json"})
                with opener.open(request,timeout=5) as response:
                    self.assertEqual(response.status,200)
                    cookie=response.headers["Set-Cookie"].split(";",1)[0]
                request=urllib.request.Request(url+"/projects",headers={"Cookie":cookie})
                with opener.open(request,timeout=5) as response:
                    self.assertTrue(any(row["code"]=="RELEASE-DEMO" for row in json.load(response)))
                    self.assertEqual(response.headers.get("Cache-Control"),"no-store")
                self.assertIn(f"Database: {self.live}",log.read_text())
                self.assertFalse((self.folder/"ipmcs.db").exists())
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__=="__main__":
    unittest.main(verbosity=2)
