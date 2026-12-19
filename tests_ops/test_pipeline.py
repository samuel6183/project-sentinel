import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import httpx
from fastapi.testclient import TestClient
from sentinel_ops import engine
from sentinel_ops.api import create_app
from sentinel_ops.inbox import process,normalize_bytes,Rejected,endpoint,submit

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.path=Path(self.tmp.name)
        self.db=self.path/'data.sqlite3'
        self.users={x:{"role":x,"token":x*40} for x in ["analyst","reviewer","auditor","ingest"]}
        self.client=TestClient(create_app(self.db,self.users))
    def tearDown(self):self.tmp.cleanup()
    def headers(self,role):return {"Authorization":"Bearer "+self.users[role]["token"]}
    def event(self,id="L1"):
        return {"event_id":id,"source":"ledger","provider":"Demo","reference":"R1","timestamp":engine.stamp(engine.now()),"status":"approved","amount_minor":42000,"currency":"KES"}
    def test_atomic_run_log(self):
        url="/api/events"
        a=self.event()
        r=self.client.post(url,json=[a],headers=self.headers("ingest"));self.assertEqual(r.status_code,200)
        self.assertEqual(self.client.post(url,json=[a],headers=self.headers("ingest")).json()["replays"],1)
        self.assertEqual(self.client.post(url,json=[self.event("L2"),{**a,"amount_minor":100}],headers=self.headers("ingest")).status_code,422)
        self.assertEqual(self.client.post(url,json=[{**a,"source":[]}],headers=self.headers("ingest")).status_code,422)
        self.assertEqual(engine.snapshot(self.db)["summary"]["events"],1)
        self.assertEqual(self.client.get("/api/pipeline",headers=self.headers("analyst")).status_code,403)
        d=self.client.get("/api/pipeline",headers=self.headers("auditor")).json()
        self.assertEqual((d["metrics"]["accepted"],d["metrics"]["rejected"],d["metrics"]["replays"]),(2,2,1))
        self.assertEqual(d["attempts"][1]["error_code"],"event_conflict")
        self.assertNotIn("L2",str(d))
        self.client.post("/api/sweep",headers=self.headers("ingest"))
        self.assertIsNotNone(engine.pipeline_status(self.db)["metrics"]["last_sweep"])
    def test_inbox_resume(self):
        inbox=self.path/"inbox";inbox.mkdir();receipts=self.path/"receipts"
        valid=json.dumps(self.event())+"\n"
        (inbox/"a.jsonl").write_text(valid)
        (inbox/"b.jsonl").write_text(valid+'{"invalid":true}\n')
        (inbox/"c.jsonl").write_text(json.dumps(self.event("L2"))+"\n")
        (inbox/"d.jsonl").write_text(valid) # identical file must be skipped
        calls=[]
        def post(rows):
            calls.append(rows)
            if rows[0]["event_id"]=="L2" and len(calls)==2:raise RuntimeError("transport_failure")
            return engine.ingest(self.db,rows,"runner")
        r=process(inbox,receipts,post)
        self.assertEqual([x["status"] for x in r],["accepted","rejected","retry","skipped"])
        r=process(inbox,receipts,post)
        self.assertEqual([x["status"] for x in r],["skipped","skipped","accepted","skipped"])
        self.assertEqual(engine.snapshot(self.db)["summary"]["events"],2)
        self.assertEqual(len(calls),3)
        self.assertEqual(len(list(receipts.glob("*.json"))),3)
    def test_secure_transport_and_bounds(self):
        with self.assertRaises(ValueError):endpoint("http://example.com")
        with self.assertRaises(ValueError):endpoint("https://name:pass@example.com")
        self.assertEqual(endpoint("http://127.0.0.1:8080/"),"http://127.0.0.1:8080")
        with self.assertRaises(Rejected):normalize_bytes(b"{}\n",".jsonl")
        with self.assertRaises(Rejected):normalize_bytes(b"a"*(1_000_001),".jsonl")
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(302,headers={"Location":"https://example.com/"}))) as c:
            with self.assertRaisesRegex(RuntimeError,"server_http_302"):submit(c,"http://127.0.0.1:8080","secret",[self.event()])
if __name__=="__main__":unittest.main()
