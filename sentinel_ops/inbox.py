"""Monitored local snapshot runner. No provider writes or credential storage.

Scans a private inbox for complete normalized CSV/JSONL files. Each file is
validated in full and submitted as one atomic API batch, up to 1000 events.
Use an atomic rename into the inbox when writing a source snapshot.
"""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit
import httpx
from .engine import canonical, now, stamp

MAX_BYTES=1_000_000
MAX_EVENTS=1000

class Rejected(ValueError):
    pass

def normalize_bytes(raw, suffix):
    if not raw or len(raw)>MAX_BYTES:raise Rejected("snapshot_size")
    try:
        text=raw.decode("utf-8-sig")
        if suffix==".csv":
            reader=csv.DictReader(io.StringIO(text,newline=""))
            if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):
                raise Rejected("invalid_csv_header")
            values=[]
            for row in reader:
                if None in row:raise Rejected("invalid_csv_columns")
                e={k:v for k,v in row.items() if v not in ("",None)}
                if "amount_minor" in e:e["amount_minor"]=int(e["amount_minor"])
                values.append(e)
                if len(values)>MAX_EVENTS:raise Rejected("too_many_events")
        elif suffix==".jsonl":
            values=[]
            for line in text.splitlines():
                if line.strip():values.append(json.loads(line))
                if len(values)>MAX_EVENTS:raise Rejected("too_many_events")
        else:raise Rejected("unsupported_format")
        if not values:raise Rejected("empty_snapshot")
        return [canonical(v) for v in values]
    except Rejected:raise
    except (ValueError,TypeError,UnicodeError,csv.Error) as exc:
        raise Rejected("invalid_snapshot") from exc

def endpoint(base):
    p=urlsplit(base)
    if p.username or p.password or p.query or p.fragment or p.path not in ("","/"):
        raise ValueError("Use a bare local HTTP or HTTPS origin")
    if p.scheme=="http" and p.hostname in {"127.0.0.1","localhost","::1"}:
        return base.rstrip("/")
    if p.scheme=="https" and p.hostname:
        return base.rstrip("/")
    raise ValueError("Remote endpoint requires HTTPS; unencrypted HTTP is loopback only")

def submit(client, base, token, rows):
    try:
        response=client.post(endpoint(base)+"/api/events",headers={"Authorization":"Bearer "+token},json=rows,follow_redirects=False)
    except httpx.HTTPError as exc:raise RuntimeError("transport_failure") from exc
    if response.status_code==422:raise Rejected("server_validation_or_conflict")
    if response.status_code!=200:raise RuntimeError("server_http_"+str(response.status_code))
    try:
        body=response.json()
        if not isinstance(body,dict) or any(type(body.get(k)) is not int or body[k]<0 for k in ("inserted","replays","new_cases","run_id")):
            raise ValueError("invalid_receipt")
        if body["inserted"]+body["replays"]!=len(rows):raise ValueError("receipt_count_mismatch")
    except ValueError as exc:raise RuntimeError("invalid_receipt") from exc
    return body

def save_receipt(path, receipt):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,encoding="utf-8",delete=False) as f:
            tmp=Path(f.name);json.dump(receipt,f,sort_keys=True);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp:tmp.unlink(missing_ok=True)

def process(inbox, receipts, post):
    inbox,receipts=Path(inbox),Path(receipts)
    if not inbox.is_dir():raise ValueError("Inbox must be an existing private directory")
    if inbox.resolve()==receipts.resolve():raise ValueError("Receipt directory must be distinct from inbox")
    reports=[]
    for path in sorted(inbox.iterdir()):
        if path.suffix.lower() not in {".csv",".jsonl"} or path.is_symlink() or not path.is_file():continue
        try:
            with path.open("rb") as f:raw=f.read(MAX_BYTES+1)
            digest=hashlib.sha256(raw).hexdigest()
        except OSError:
            reports.append({"status":"retry","code":"file_unreadable"});continue
        # For oversized inputs the prefix hash is diagnostic only; no checkpoint.
        if len(raw)>MAX_BYTES:
            reports.append({"status":"rejected","code":"snapshot_size"});continue
        key=digest+"-"+path.suffix[1:].lower()
        receipt_path=receipts/(key+".json")
        try:
            old=json.loads(receipt_path.read_text())
            if old.get("status") in {"accepted","rejected"}:
                reports.append({"fingerprint":digest,"status":"skipped","previous":old["status"]});continue
        except (FileNotFoundError,ValueError):pass
        result={"fingerprint":digest,"at":stamp(now())}
        try:
            rows=normalize_bytes(raw,path.suffix.lower())
            result.update(status="accepted",**post(rows))
        except Rejected as exc:
            result.update(status="rejected",code=str(exc))
        except RuntimeError as exc:
            result.update(status="retry",code=str(exc))
        # No filename, source record, raw payload or token in receipt.
        save_receipt(receipt_path,result)
        reports.append(result)
    return reports

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inbox",required=True);p.add_argument("--receipts",required=True)
    p.add_argument("--url",default="http://127.0.0.1:8080")
    p.add_argument("--interval",type=int,default=0,help="0 = one scan; positive seconds = repeat")
    args=p.parse_args()
    if args.interval!=0 and args.interval<5:p.error("Use at least five seconds")
    token=os.environ.get("SENTINEL_INGEST_TOKEN","")
    if not token:p.error("Set SENTINEL_INGEST_TOKEN privately")
    base=endpoint(args.url)
    with httpx.Client(timeout=60,follow_redirects=False) as client:
        while True:
            reports=process(args.inbox,args.receipts,lambda rows:submit(client,base,token,rows))
            for r in reports:print(json.dumps(r,sort_keys=True),flush=True)
            # Sweep after each scan; source submissions never call payment APIs.
            try:
                r=client.post(base+"/api/sweep",headers={"Authorization":"Bearer "+token},follow_redirects=False)
                print(json.dumps({"sweep_http":r.status_code},sort_keys=True),flush=True)
            except httpx.HTTPError:
                print(json.dumps({"sweep":"transport_failure"}),flush=True)
            if args.interval==0:break
            time.sleep(args.interval)

if __name__=="__main__":main()
