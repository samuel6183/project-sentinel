import tempfile
import unittest
from pathlib import Path
from datetime import timedelta
from fastapi.testclient import TestClient
from sentinel_ops import engine
from sentinel_ops.api import create_app
from sentinel_ops.demo import demo_events, demo_anomaly
from sentinel_ops.loader import read_events

class OpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/"ops.sqlite3"
        self.asof = engine.now()
        self.users = {x:{"role":x,"token":x*40} for x in ["analyst","reviewer","auditor","ingest"]}
        self.client = TestClient(create_app(self.path,self.users))
    def tearDown(self):
        self.tmp.cleanup()
    def event(self, eid="L1", source="ledger", amount=10000, status="approved", age=48, **extra):
        return dict(event_id=eid,source=source,amount_minor=amount,status=status,provider="Demo",reference="R1",
                    timestamp=engine.stamp(self.asof-timedelta(hours=age)),currency="KES",**extra)
    def auth(self,r):
        return {"Authorization":"Bearer "+self.users[r]["token"]}
    def test_idempotency_conflict_atomic(self):
        a = self.event()
        self.assertEqual(engine.ingest(self.path,[a,a],"loader")["inserted"],1)
        self.assertEqual(engine.ingest(self.path,[a],"loader")["replays"],1)
        with self.assertRaises(ValueError):
            engine.ingest(self.path,[self.event("L2"),{**a,"amount_minor":123}],"loader")
        self.assertEqual(engine.snapshot(self.path)["summary"]["events"],1)
    def test_reconciliation_sweep_and_late_arrival(self):
        engine.ingest(self.path,[self.event(age=1)],"loader",asof=self.asof)
        self.assertEqual(engine.snapshot(self.path)["summary"]["cases"],0)
        engine.sweep(self.path,"loader",asof=self.asof+timedelta(hours=24))
        c=engine.snapshot(self.path)["cases"][0]
        self.assertEqual(c["rule"],"missing_provider")
        engine.ingest(self.path,[self.event("P1","provider",amount=11000,status="failed")],"loader",asof=self.asof+timedelta(hours=24))
        cases={x["rule"]:x for x in engine.snapshot(self.path)["cases"]}
        self.assertFalse(cases["missing_provider"]["observed"])
        self.assertIn("amount_mismatch",cases);self.assertIn("status_mismatch",cases)
    def test_case_workflow_roles_and_stale_revision(self):
        engine.ingest(self.path,[self.event(),self.event("L2")],"loader")
        c=next(x for x in engine.snapshot(self.path)["cases"] if x["rule"]=="duplicate_ledger")
        url="/api/cases/"+c["id"]+"/action"
        def action(role,op,revision):
            return self.client.post(url,json={"action":op,"note":"Reviewed demo evidence","revision":revision},headers=self.auth(role))
        self.assertEqual(action("auditor","claim",1).status_code,403)
        self.assertEqual(action("analyst","claim",1).status_code,200)
        self.assertEqual(action("analyst","submit",1).status_code,409)
        self.assertEqual(action("analyst","submit",2).status_code,200)
        self.assertEqual(action("analyst","close",3).status_code,403)
        self.assertEqual(action("reviewer","return",3).json()["status"],"investigating")
        self.assertEqual(action("analyst","submit",4).status_code,200)
        self.assertEqual(action("reviewer","close",5).json()["status"],"closed")
        engine.ingest(self.path,[self.event("L3")],"loader")
        c=engine.case_detail(self.path,c["id"])["case"]
        self.assertEqual(c["status"],"open");self.assertIsNone(c["owner"])
        self.assertGreater(c["revision"],6)
    def test_auth_and_ingest_validation(self):
        self.assertEqual(self.client.get("/api/overview").status_code,401)
        self.assertEqual(self.client.get("/api/overview",headers=self.auth("ingest")).status_code,403)
        self.assertEqual(self.client.post("/api/events",json=[self.event()],headers=self.auth("analyst")).status_code,403)
        self.assertEqual(self.client.post("/api/events",json=[self.event(amount=True)],headers=self.auth("ingest")).status_code,422)
        self.assertEqual(self.client.post("/api/events",json=[self.event()],headers=self.auth("ingest")).status_code,200)
        self.assertEqual(self.client.get("/api/export",headers=self.auth("auditor")).status_code,200)
        self.assertEqual(self.client.get("/api/audit",headers=self.auth("analyst")).status_code,403)
        self.assertEqual(self.client.get("/api/audit",headers=self.auth("auditor")).status_code,200)
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.get("/assets/app.js").status_code,200)
    def test_staff_and_complaints(self):
        rows=[self.event("A","staff",status="adjustment",actor_id="STAFF-1")]
        rows += [self.event(f"S{i}","support",amount=0,status="complaint") for i in range(3)]
        engine.ingest(self.path,rows,"loader")
        self.assertEqual({x["rule"] for x in engine.snapshot(self.path)["cases"]},{"repeat_complaints","unapproved_adjustment"})
    def test_adapter_and_matching(self):
        f=Path(self.tmp.name)/"events.csv"
        f.write_text("event_id,source,provider,reference,timestamp,status,amount_minor,currency\n"
            +f"L1,ledger,Demo,R1,{engine.stamp(self.asof)},approved,10000,KES\n"
            +f"P1,provider,Demo,R1,{engine.stamp(self.asof)},approved,10000,KES\n")
        rows=list(read_events(f))
        engine.ingest(self.path,rows,"loader")
        s=engine.snapshot(self.path)["summary"]
        self.assertEqual((s["matched_groups"],s["reconciliation_groups"],s["unmatched_groups"]),(1,1,0))
        self.assertEqual(self.client.post("/api/demo",headers=self.auth("ingest")).status_code,403)
    def test_demo(self):
        events=demo_events(self.asof,n=20)
        r=engine.ingest(self.path,events,"loader",demo_anomaly,asof=self.asof)
        self.assertEqual(r["inserted"],len(events));self.assertGreater(r["new_cases"],0)
        self.assertEqual(engine.ingest(self.path,events,"loader",demo_anomaly,asof=self.asof)["new_cases"],0)
        self.assertEqual(engine.snapshot(self.path)["summary"]["sources"],4)

if __name__=="__main__":
    unittest.main()
