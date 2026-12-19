"""Run a loopback-only fictional demo and print independently generated access tokens."""
import argparse
import secrets
import uvicorn
from pathlib import Path
from .api import create_app
from .engine import ingest, connect
from .demo import demo_events, demo_anomaly

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default="data/sentinel_ops_demo.sqlite3")
    args = parser.parse_args()
    users = {role: {"role":role,"token":secrets.token_urlsafe(36)}
             for role in ("analyst","reviewer","auditor","ingest")}
    path = Path(args.db)
    db = connect(path)
    try:
        empty = db.execute("SELECT count(*) FROM events").fetchone()[0] == 0
    finally:
        db.close()
    if empty:
        print("Demo seeded:", ingest(path, demo_events(), "demo-bootstrap", demo_anomaly))
    print("Fictional data only. Open http://127.0.0.1:"+str(args.port), flush=True)
    for role, config in users.items():
        print(f"{role}: {config['token']}", flush=True)
    uvicorn.run(create_app(path, users, demo=True), host="127.0.0.1", port=args.port)

if __name__ == "__main__":
    main()
