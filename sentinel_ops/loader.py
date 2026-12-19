"""Generic CSV/JSONL adapter; use with authorized, pseudonymized synthetic exports."""
import argparse
import csv
import json
import os
from pathlib import Path
import urllib.request
from .engine import canonical


def read_events(path):
    path = Path(path)
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix.lower() == ".csv":
            for row in csv.DictReader(f):
                if None in row:
                    raise ValueError("Unexpected CSV columns")
                raw = {k:v for k,v in row.items() if v not in ("", None)}
                if "amount_minor" in raw:
                    raw["amount_minor"] = int(raw["amount_minor"])
                yield canonical(raw)
        elif path.suffix.lower() == ".jsonl":
            for line in f:
                if line.strip():
                    yield canonical(json.loads(line))
        else:
            raise ValueError("Expected .csv or .jsonl")


def send(base, token, path, data=None):
    headers = {"Authorization":"Bearer "+token}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()
    req = urllib.request.Request(base.rstrip("/")+path, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("SENTINEL_INGEST_TOKEN")
    if not token:
        parser.error("Set SENTINEL_INGEST_TOKEN in the environment")
    for file in args.files:
        batch = []
        for row in read_events(file):
            batch.append(row)
            if len(batch)==500:
                print(send(args.url,token,"/api/events",batch));batch=[]
        if batch:
            print(send(args.url,token,"/api/events",batch))
    if args.sweep:
        print(send(args.url,token,"/api/sweep"))

if __name__ == "__main__":
    main()
