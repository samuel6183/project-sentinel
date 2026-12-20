"""Read-only incremental connector for an explicitly authorized normalized SQL view.

Credentials are server-side environment variables only. Source rows must be
immutable final events with a positive, strictly increasing committed sequence.
"""
import argparse
import os
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from . import engine

FIELDS=("event_id","source","provider","reference","timestamp","status","amount_minor","currency","actor_id","approval_reference")
VIEW_RE=re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}(\.[A-Za-z_][A-Za-z0-9_]{0,62})?$")

class SourceError(RuntimeError):pass

@dataclass(frozen=True)
class SourceConfig:
    kind:str
    dsn:str=field(repr=False)
    view:str
    source_id:str
    def __post_init__(self):
        if self.kind not in {"postgresql","sqlite"} or not self.dsn:raise ValueError("Unsupported or unconfigured source database")
        if not VIEW_RE.fullmatch(self.view):raise ValueError("Use an approved view name, not arbitrary SQL")
        engine.identifier(self.source_id,"database source ID")

def config_from_env():
    kind=os.environ.get("SENTINEL_SOURCE_DB_KIND","")
    if not kind:return None
    return SourceConfig(kind,os.environ.get("SENTINEL_SOURCE_DB_DSN",""),
                        os.environ.get("SENTINEL_SOURCE_DB_VIEW","sentinel_events"),
                        os.environ.get("SENTINEL_SOURCE_DB_ID","primary"))

def fetch(config,after,limit):
    if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=1000:
        raise ValueError("Invalid checkpoint or page size")
    quoted=".".join('"'+part+'"' for part in config.view.split("."))
    fields=",".join('"'+f+'"' for f in ("sequence_id",)+FIELDS)
    rows=[]
    try:
        if config.kind=="sqlite":
            path=Path(config.dsn).resolve()
            con=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=5)
            try:
                con.execute("PRAGMA query_only=ON")
                rows=con.execute(f"SELECT {fields} FROM {quoted} WHERE sequence_id>? ORDER BY sequence_id LIMIT ?",(after,limit+1)).fetchall()
            finally:con.close()
        else:
            import psycopg
            # Explicit read-only transaction even if upstream account is misconfigured.
            with psycopg.connect(config.dsn,connect_timeout=10,options="-c default_transaction_read_only=on -c statement_timeout=15000") as con:
                with con.cursor() as cur:
                    cur.execute(f"SELECT {fields} FROM {quoted} WHERE sequence_id>%s ORDER BY sequence_id LIMIT %s",(after,limit+1))
                    rows=cur.fetchall()
    except Exception as exc:
        # No DSN, upstream record or provider response is returned.
        raise SourceError("Database read failed; verify connection, permissions and normalized view") from exc
    if len(rows)>limit and rows[limit][0]==rows[limit-1][0]:
        raise SourceError("Source sequence not unique at page boundary")
    rows=rows[:limit]
    result=[];last=after
    for row in rows:
        seq=row[0]
        if type(seq) is not int or seq<=last:
            raise SourceError("Source sequence must be unique and strictly increasing")
        e=dict(zip(FIELDS,row[1:]))
        if isinstance(e["timestamp"],datetime):e["timestamp"]=e["timestamp"].isoformat()
        try:e=engine.canonical(e)
        except (ValueError,TypeError) as exc:raise SourceError("Invalid normalized source row; checkpoint unchanged") from exc
        result.append(e);last=seq
    return result,last

def checkpoint(path,config):
    db=engine.connect(path)
    try:
        row=db.execute("SELECT sequence_id FROM db_checkpoints WHERE source_id=?",(config.source_id,)).fetchone()
        return row[0] if row else 0
    finally:db.close()

def status(path,config):
    if not config:return {"configured":False}
    return {"configured":True,"kind":config.kind,"source_id":config.source_id,"view":config.view,
            "checkpoint":checkpoint(path,config)}

def sync(path,config,actor,anomaly=None,limit=500):
    after=checkpoint(path,config)
    started=engine.now()
    try:rows,last=fetch(config,after,limit)
    except SourceError:
        engine.failed_attempt(path,"database_sync",actor,started,None,0,"source_read_failed")
        raise
    if not rows:return {"inserted":0,"replays":0,"new_cases":0,"checkpoint":after,"source_rows":0}
    # Destination transaction commits first. A crash before checkpoint update leads
    # to harmless replay; an error/immutable conflict leaves checkpoint unchanged.
    r=engine.ingest(path,rows,actor,anomaly)
    db=engine.connect(path)
    try:
        with db:
            db.execute("""INSERT INTO db_checkpoints(source_id,sequence_id,updated_at) VALUES(?,?,?)
              ON CONFLICT(source_id) DO UPDATE SET sequence_id=max(sequence_id,excluded.sequence_id),
              updated_at=excluded.updated_at""",(config.source_id,last,engine.stamp(engine.now())))
            engine.audit(db,actor,"database_checkpoint",source=config.source_id,sequence=last,run_id=r["run_id"])
    finally:db.close()
    return {**r,"checkpoint":checkpoint(path,config),"source_rows":len(rows)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default=os.environ.get("SENTINEL_DB","data/sentinel_ops.sqlite3"))
    p.add_argument("--interval",type=int,default=0)
    p.add_argument("--limit",type=int,default=500)
    args=p.parse_args()
    if args.interval not in {0} and args.interval<5:p.error("Polling interval must be at least 5 seconds")
    config=config_from_env()
    if not config:p.error("Configure source database environment variables; see docs/DATA_SOURCES.md")
    import json
    while True:
        try:print(json.dumps(sync(args.db,config,"database-runner")),flush=True)
        except (ValueError,SourceError):print(json.dumps({"status":"failed","reason":"source_or_validation_failure"}),flush=True)
        if args.interval==0:break
        time.sleep(args.interval)

if __name__=="__main__":main()
