"""Rebuild the public interactive demo fixture from the original simulation engine.

Run at the repository root: python -m demo_site.generate_fixture
"""
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from sentinel_ops.engine import ingest,snapshot,case_detail,audit_log
from sentinel_ops.demo import demo_events,demo_anomaly

def generate():
    asof=datetime(2026,12,19,12,0,tzinfo=timezone.utc)
    with TemporaryDirectory() as d:
        db=Path(d)/'demo.sqlite3'
        ingest(db,demo_events(asof),'demo-bootstrap',demo_anomaly,asof=asof)
        data=snapshot(db)
        data['details']={c['id']:case_detail(db,c['id']) for c in data['cases']}
        data['audit']=audit_log(db)
        out=Path(__file__).parent/'assets'/'fixture.json'
        out.write_text(json.dumps(data,separators=(',',':')))
        print(data['summary'])

if __name__=='__main__':generate()
