import io,json,sqlite3,tempfile,unittest
from pathlib import Path
from datetime import datetime
from fastapi.testclient import TestClient
import openpyxl
from reportlab.platypus import SimpleDocTemplate,Table,TableStyle
from reportlab.lib import colors
from sentinel_ops import engine,documents,database_source
from sentinel_ops.api import create_app

HEADER=["ID","Reference","Date","Amount"]
VALUE=["DOC01","REF01","2026-12-17T10:00:00+03:00","4200.50"]
CONFIG={"mapping":{"event_id":"ID","reference":"Reference","timestamp":"Date","amount_minor":"Amount"},
        "defaults":{"source":"ledger","provider":"DemoBank","status":"approved","currency":"KES"},
        "amount_units":"kes","date_format":"iso","timezone":"require_offset"}

def make_csv():
    return (",".join(HEADER)+"\n"+",".join(VALUE)+"\n").encode()

def make_xlsx():
    wb=openpyxl.Workbook();ws=wb.active;ws.append(HEADER);ws.append(VALUE);f=io.BytesIO();wb.save(f);wb.close();return f.getvalue()

def make_pdf():
    f=io.BytesIO();t=Table([HEADER,VALUE],colWidths=[70,80,180,90])
    t.setStyle(TableStyle([("GRID",(0,0),(-1,-1),0.5,colors.black)]))
    SimpleDocTemplate(f).build([t]);return f.getvalue()

def fixture_source(path):
    c=sqlite3.connect(path)
    c.execute("""CREATE TABLE feed(sequence_id INTEGER PRIMARY KEY,event_id TEXT,source TEXT,provider TEXT,
        reference TEXT,timestamp TEXT,status TEXT,amount_minor INTEGER,currency TEXT,actor_id TEXT,approval_reference TEXT)""")
    c.execute("CREATE VIEW sentinel_events AS SELECT * FROM feed")
    c.commit();c.close()

def add(path,seq,event_id,reference="R1",amount=10000):
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO feed VALUES(?,?,?,?,?,?,?,?,?,?,?)",(seq,event_id,"ledger","DemoBank",reference,
        "2026-12-17T10:00:00Z","approved",amount,"KES",None,None))

class DataSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.db=root/"dest.sqlite3";self.upstream=root/"upstream.sqlite3";fixture_source(self.upstream)
        self.config=database_source.SourceConfig("sqlite",str(self.upstream),"sentinel_events","test-source")
        self.users={r:{"role":r,"token":r*40} for r in ["ingest","auditor","analyst","reviewer"]}
        self.client=TestClient(create_app(self.db,self.users,source_config=self.config))
    def tearDown(self):self.tmp.cleanup()
    def headers(self,role="ingest",**extra):return {"Authorization":"Bearer "+self.users[role]["token"],**extra}
    def test_all_document_formats(self):
        for fmt,raw in [("csv",make_csv()),("xlsx",make_xlsx()),("pdf",make_pdf())]:
            self.assertEqual(documents.inspect(raw,fmt)["headers"],HEADER)
            rows,d=documents.normalize(raw,fmt,CONFIG)
            self.assertEqual(rows[0]["amount_minor"],420050)
            self.assertEqual(rows[0]["timestamp"],"2026-12-17T07:00:00+00:00")
    def test_preview_confirmation_and_replay(self):
        raw=make_csv();hdr=self.headers(**{"X-Sentinel-Mapping":json.dumps(CONFIG)})
        self.assertEqual(self.client.post("/api/documents/inspect?format=csv",content=raw,headers=self.headers("analyst")).status_code,403)
        x=self.client.post("/api/documents/preview?format=csv",content=raw,headers=hdr)
        self.assertEqual(x.status_code,200,x.text);self.assertEqual(x.json()["row_count"],1)
        self.assertEqual(engine.snapshot(self.db)["summary"]["events"],0)
        self.assertEqual(self.client.post("/api/documents/import?format=csv",content=raw,headers=hdr).status_code,409)
        hdr["X-Sentinel-Digest"]=x.json()["digest"]
        changed=raw.replace(b"4200.50",b"4200.60")
        self.assertEqual(self.client.post("/api/documents/import?format=csv",content=changed,headers=hdr).status_code,409)
        self.assertEqual(self.client.post("/api/documents/import?format=csv",content=raw,headers=hdr).json()["inserted"],1)
        self.assertEqual(self.client.post("/api/documents/import?format=csv",content=raw,headers=hdr).json()["replays"],1)
    def test_reject_parse_ambiguity(self):
        with self.assertRaises(documents.DocumentError):documents.normalize(make_csv().replace(b"4200.50",b"-42"),"csv",CONFIG)
        wb=openpyxl.Workbook();wb.active.append(HEADER);wb.active.append(["A","R","2026-12-17T10:00:00Z","=2+2"])
        f=io.BytesIO();wb.save(f)
        with self.assertRaises(documents.DocumentError):documents.inspect(f.getvalue(),"xlsx")
        f=io.BytesIO();from reportlab.pdfgen.canvas import Canvas
        c=Canvas(f);c.drawString(50,700,"This is not a structured transaction table");c.save()
        with self.assertRaises(documents.DocumentError):documents.inspect(f.getvalue(),"pdf")
    def test_database_incremental_and_conflict(self):
        add(self.upstream,1,"DB1"); add(self.upstream,2,"DB2","R2")
        self.assertEqual(self.client.get("/api/source",headers=self.headers("analyst")).status_code,403)
        self.assertTrue(self.client.post("/api/source/test",headers=self.headers()).json()["connected"])
        r=self.client.post("/api/source/sync",headers=self.headers()).json()
        self.assertEqual((r["inserted"],r["checkpoint"]),(2,2))
        self.assertEqual(self.client.post("/api/source/sync",headers=self.headers()).json()["source_rows"],0)
        add(self.upstream,3,"DB1","R1",20000)
        self.assertEqual(self.client.post("/api/source/sync",headers=self.headers()).status_code,422)
        self.assertEqual(database_source.checkpoint(self.db,self.config),2)
        self.assertEqual(engine.snapshot(self.db)["summary"]["events"],2)
    def test_database_boundary_and_invalid_view(self):
        with self.assertRaises(ValueError):database_source.SourceConfig("sqlite",str(self.upstream),"feed;drop table feed","x")
        add(self.upstream,1,"X1");add(self.upstream,2,"X2")
        rows,last=database_source.fetch(self.config,0,1)
        self.assertEqual(len(rows),1);self.assertEqual(last,1)
        self.assertNotIn(str(self.upstream),repr(self.config))

if __name__=="__main__":unittest.main()
