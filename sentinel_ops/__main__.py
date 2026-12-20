"""Run a loopback-only pilot and print independently generated access tokens."""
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
    parser.add_argument("--db")
    parser.add_argument("--private", action="store_true", help="Start with no synthetic seed and no demo anomaly model")
    args = parser.parse_args()
    users = {role: {"role":role,"token":secrets.token_urlsafe(36)}
             for role in ("analyst","reviewer","auditor","ingest")}
    path = Path(args.db or ("data/sentinel_ops_private.sqlite3" if args.private else "data/sentinel_ops_demo.sqlite3"))
    if args.private and path.name == "sentinel_ops_demo.sqlite3":
        parser.error("Choose a separate private database")
    db = connect(path)
    try:
        empty = db.execute("SELECT count(*) FROM events").fetchone()[0] == 0
    finally:
        db.close()
    if empty and not args.private:
        print("Demo seeded:", ingest(path, demo_events(), "demo-bootstrap", demo_anomaly))
    print(("Authorized pseudonymized test data only." if args.private else "Fictional data only.")+" Open http://127.0.0.1:"+str(args.port), flush=True)
    for role, config in users.items():
        print(f"{role}: {config['token']}", flush=True)
    uvicorn.run(create_app(path, users, demo=not args.private), host="127.0.0.1", port=args.port)

if __name__ == "__main__":
    main()
