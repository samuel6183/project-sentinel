import tempfile
from pathlib import Path
import unittest
import httpx
from sentinel_ops.connectors import *
from sentinel_ops.loader import read_events

KEY="x"*48
TIME="2026-12-18T12:00:00Z"
PAY={"domain":"test","id":123,"status":"success","reference":"ref-secret-example","created_at":TIME,"amount":420000,"currency":"KES","customer":{"email":"fake@example.invalid"}}
TICKET={"id":5,"created_at":TIME,"tags":["sentinel_test_payment_complaint"],"custom_fields":[{"id":37,"value":PAY["reference"]}],"description":"private test message"}

class ConnectorTests(unittest.TestCase):
    def test_mapping_and_join(self):
        a,_=normalize_paystack(PAY,KEY)
        b,_=normalize_zendesk(TICKET,KEY,37)
        c=normalize_ledger(dict(event_id="test-ledger",reference=PAY["reference"],timestamp=TIME,status="approved",amount_minor=420000,currency="KES"),KEY)
        self.assertEqual(a["reference"],b["reference"])
        self.assertEqual(a["reference"],c["reference"])
        self.assertNotIn(PAY["reference"],str(a))
        self.assertNotIn("fake@example",str(a))
        self.assertNotIn("private test message",str(b))
        with self.assertRaises(ValueError):normalize_paystack({**PAY,"domain":"live"},KEY)
        self.assertEqual(normalize_paystack({**PAY,"currency":"USD"},KEY)[1],"non_kes")
        self.assertIsNone(normalize_zendesk({**TICKET,"tags":[]},KEY,37)[0])
    def test_paystack_pagination(self):
        def handler(request):
            self.assertEqual(request.url.host,"api.paystack.co")
            self.assertEqual(request.method,"GET")
            page=int(request.url.params["page"])
            return httpx.Response(200,json={"status":True,"data":[{**PAY,"id":page}],"meta":{"pageCount":2}})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            events,skip=pull_paystack(c,"sk_test_fixture",KEY,"2026-12-01T00:00:00Z","2026-12-19T00:00:00Z")
            self.assertEqual(len(events),2)
            with self.assertRaises(ValueError):pull_paystack(c,"sk_live_fixture",KEY,TIME,TIME)
            with self.assertRaises(RuntimeError):pull_paystack(c,"sk_test_fixture",KEY,"2026-12-01T00:00:00Z","2026-12-19T00:00:00Z",max_pages=1)
    def test_zendesk_cursor(self):
        def handler(request):
            self.assertEqual(request.url.host,"demo.zendesk.com")
            more="page[after]" not in request.url.params
            return httpx.Response(200,json={"tickets":[{**TICKET,"id":1 if more else 2}],"meta":{"has_more":more,"after_cursor":"next" if more else None}})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            with self.assertRaises(ValueError):pull_zendesk(c,"demo","token",KEY,37)
            self.assertEqual(len(pull_zendesk(c,"demo","token",KEY,37,confirmed_test=True)[0]),2)
    def test_failed_response_and_snapshot(self):
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(429,json={"error":"do not print"}))) as c:
            with self.assertRaisesRegex(RuntimeError,"HTTP 429"):get_json(c,PAYSTACK_URL,"secret",{})
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"test.jsonl";e,_=normalize_paystack(PAY,KEY)
            write_snapshot(path,[e]);self.assertEqual(list(read_events(path)),[e])
            with self.assertRaises(ValueError):write_snapshot(path,[e])

if __name__=="__main__":unittest.main()
