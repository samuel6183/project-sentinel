"""Transactional event ingestion and explainable operational risk signals."""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

SOURCES = {"ledger", "provider", "support", "staff"}
STATUSES = {"approved", "failed", "pending", "complaint", "adjustment"}
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")
RULES = {
    "duplicate_ledger": ("Duplicate ledger records", "high"),
    "duplicate_provider": ("Duplicate provider records", "high"),
    "amount_mismatch": ("Settlement amount mismatch", "high"),
    "status_mismatch": ("Payment status mismatch", "high"),
    "missing_provider": ("Provider record overdue", "medium"),
    "missing_ledger": ("Ledger record overdue", "medium"),
    "unapproved_adjustment": ("Adjustment without approval evidence", "high"),
    "repeat_complaints": ("Repeated complaints", "medium"),
    "amount_anomaly": ("Unusual amount against demo baseline", "low"),
}
GRACE = timedelta(hours=24)


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def stamp(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO-8601 string with timezone")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid timestamp") from exc
    if dt.tzinfo is None:
        raise ValueError("Timestamp timezone required")
    return stamp(dt)


def identifier(v, name):
    if not isinstance(v, str) or not ID.fullmatch(v):
        raise ValueError(f"Invalid {name}")
    return v


def canonical(raw):
    if not isinstance(raw, dict):
        raise ValueError("Event must be an object")
    allowed = {"event_id", "source", "provider", "reference", "timestamp", "status",
               "amount_minor", "currency", "actor_id", "approval_reference"}
    if set(raw) - allowed:
        raise ValueError("Unknown event fields")
    source = raw.get("source")
    if not isinstance(source, str) or source not in SOURCES:
        raise ValueError("Invalid source")
    status = raw.get("status")
    if not isinstance(status, str) or status not in ({"approved", "failed", "pending"} if source in {"ledger", "provider"} else
                      {"complaint"} if source == "support" else {"adjustment"}):
        raise ValueError("Invalid source/status combination")
    value = raw.get("amount_minor", 0)
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError("amount_minor must be a non-negative integer")
    if source in {"ledger", "provider", "staff"} and value <= 0:
        raise ValueError("Financial event amount must be positive")
    currency = raw.get("currency", "KES")
    if currency != "KES":
        raise ValueError("Pilot supports KES only")
    e = {k: identifier(raw.get(k), k) for k in ("event_id", "provider", "reference")}
    e.update(source=source, status=status, timestamp=timestamp(raw.get("timestamp")),
             amount_minor=value, currency=currency)
    for k in ("actor_id", "approval_reference"):
        v = raw.get(k)
        e[k] = identifier(v, k) if v is not None else None
    if source == "staff" and not e["actor_id"]:
        raise ValueError("Staff adjustment requires pseudonymous actor_id")
    return e


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
 event_id TEXT PRIMARY KEY, source TEXT NOT NULL, provider TEXT NOT NULL,
 reference TEXT NOT NULL, timestamp TEXT NOT NULL, payload TEXT NOT NULL,
 received_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_group ON events(provider, reference, source);
CREATE TABLE IF NOT EXISTS cases (
 id TEXT PRIMARY KEY, provider TEXT NOT NULL, reference TEXT NOT NULL,
 rule TEXT NOT NULL, severity TEXT NOT NULL, status TEXT NOT NULL,
 evidence TEXT NOT NULL, observed INTEGER NOT NULL, owner TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS cases_state ON cases(status, severity);
CREATE TABLE IF NOT EXISTS db_checkpoints (
 source_id TEXT PRIMARY KEY, sequence_id INTEGER NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pipeline_attempts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, actor TEXT NOT NULL,
 started_at TEXT NOT NULL, finished_at TEXT NOT NULL, status TEXT NOT NULL,
 fingerprint TEXT, input_count INTEGER NOT NULL, inserted INTEGER NOT NULL,
 replays INTEGER NOT NULL, new_cases INTEGER NOT NULL, error_code TEXT);
CREATE INDEX IF NOT EXISTS pipeline_recent ON pipeline_attempts(finished_at,status);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, case_id TEXT, details TEXT NOT NULL);
"""


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def audit(db, actor, action, cid=None, **details):
    db.execute("INSERT INTO audit(at,actor,action,case_id,details) VALUES(?,?,?,?,?)",
               (stamp(now()), actor, action, cid, json.dumps(details, sort_keys=True)))


def signal(rule, events):
    return rule, sorted(e["event_id"] for e in events)


def evaluate(events, asof, anomaly=None):
    ledger = [e for e in events if e["source"] == "ledger"]
    provider = [e for e in events if e["source"] == "provider"]
    support = [e for e in events if e["source"] == "support"]
    staff = [e for e in events if e["source"] == "staff" and not e["approval_reference"]]
    if len(ledger) > 1:
        yield signal("duplicate_ledger", ledger)
    if len(provider) > 1:
        yield signal("duplicate_provider", provider)
    if len(ledger) == len(provider) == 1:
        a, b = ledger[0], provider[0]
        if a["amount_minor"] != b["amount_minor"]:
            yield signal("amount_mismatch", [a, b])
        if a["status"] != b["status"]:
            yield signal("status_mismatch", [a, b])
    for left, right, rule in [(ledger, provider, "missing_provider"), (provider, ledger, "missing_ledger")]:
        overdue = [x for x in left if x["status"] == "approved" and datetime.fromisoformat(x["timestamp"]) <= asof - GRACE]
        if overdue and not right:
            yield signal(rule, overdue)
    if staff:
        yield signal("unapproved_adjustment", staff)
    if len(support) >= 3:
        yield signal("repeat_complaints", support)
    if anomaly:
        unusual = [e for e in ledger if anomaly(e["amount_minor"])]
        if unusual:
            yield signal("amount_anomaly", unusual)


def case_id(provider, reference, rule):
    return "SN-" + hashlib.sha256(json.dumps([provider, reference, rule]).encode()).hexdigest()[:24]


def refresh(db, provider, reference, asof, anomaly=None):
    events = [json.loads(r[0]) for r in db.execute(
        "SELECT payload FROM events WHERE provider=? AND reference=?", (provider, reference))]
    present = dict(evaluate(events, asof, anomaly))
    prior = {r["rule"]: r for r in db.execute("SELECT * FROM cases WHERE provider=? AND reference=?", (provider, reference))}
    created = 0
    for rule, ids in present.items():
        cid = case_id(provider, reference, rule)
        evidence = json.dumps(ids)
        old = prior.get(rule)
        if old is None:
            db.execute("INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (cid, provider, reference, rule, RULES[rule][1], "open", evidence, 1, None, stamp(asof), stamp(asof), 1))
            audit(db, "pipeline", "case_created", cid, rule=rule, evidence=ids)
            created += 1
        elif old["evidence"] != evidence or not old["observed"]:
            db.execute("UPDATE cases SET evidence=?,observed=1,status='open',owner=NULL,updated_at=?,revision=revision+1 WHERE id=?",
                       (evidence, stamp(asof), cid))
            audit(db, "pipeline", "new_evidence_reopened", cid, evidence=ids)
    for rule, old in prior.items():
        if rule not in present and old["observed"]:
            db.execute("UPDATE cases SET observed=0,updated_at=?,revision=revision+1,status=CASE WHEN status='review' THEN 'open' ELSE status END,owner=CASE WHEN status='review' THEN NULL ELSE owner END WHERE id=?", (stamp(asof), old["id"]))
            audit(db, "pipeline", "signal_cleared", old["id"])
    return created


def record_attempt(db, kind, actor, started, status, fingerprint=None, count=0,
                   inserted=0, replays=0, cases=0, error_code=None):
    cursor = db.execute("""INSERT INTO pipeline_attempts(
       kind,actor,started_at,finished_at,status,fingerprint,input_count,
       inserted,replays,new_cases,error_code) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
       (kind,actor,stamp(started),stamp(now()),status,fingerprint,count,
        inserted,replays,cases,error_code))
    return cursor.lastrowid


def failed_attempt(path, kind, actor, started, fingerprint, count, code):
    db = connect(path)
    try:
        with db:
            record_attempt(db,kind,actor,started,"rejected",fingerprint,count,error_code=code)
    finally:
        db.close()


def ingest(path, rows, actor, anomaly=None, asof=None):
    started=now()
    count=len(rows) if isinstance(rows,list) else 0
    fingerprint=None
    asof=asof or started
    try:
        if not isinstance(rows,list) or not 1<=count<=1000:
            raise ValueError("Batch must contain 1–1000 events")
        events=[canonical(row) for row in rows]
        records=sorted(json.dumps(e,sort_keys=True,separators=(",",":")) for e in events)
        fingerprint=hashlib.sha256(("\n".join(records)).encode()).hexdigest()
        if any(datetime.fromisoformat(e["timestamp"])>asof+timedelta(minutes=5) for e in events):
            raise ValueError("Event timestamp more than five minutes in the future")
    except ValueError:
        failed_attempt(path,"ingest",actor,started,fingerprint,count,"validation_error")
        raise
    db=connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        groups,inserted,duplicates=set(),0,0
        for e in events:
            payload=json.dumps(e,sort_keys=True)
            old=db.execute("SELECT payload FROM events WHERE event_id=?",(e["event_id"],)).fetchone()
            if old:
                if old[0]!=payload:raise ValueError("Event ID conflict: "+e["event_id"])
                duplicates+=1
                continue
            db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                       (e["event_id"],e["source"],e["provider"],e["reference"],e["timestamp"],payload,stamp(asof)))
            inserted+=1
            groups.add((e["provider"],e["reference"]))
        alerts=sum(refresh(db,*g,asof,anomaly) for g in sorted(groups))
        run_id=record_attempt(db,"ingest",actor,started,"accepted",fingerprint,count,inserted,duplicates,alerts)
        audit(db,actor,"ingest",inserted=inserted,replays=duplicates,new_cases=alerts,run_id=run_id)
        db.commit()
        return {"inserted":inserted,"replays":duplicates,"new_cases":alerts,"run_id":run_id}
    except Exception as exc:
        db.rollback()
        # Error record is committed separately after financial-event rollback.
        code="event_conflict" if isinstance(exc,ValueError) else "internal_failure"
        failed_attempt(path,"ingest",actor,started,fingerprint,count,code)
        raise
    finally:
        db.close()


def sweep(path, actor, anomaly=None, asof=None):
    started=now()
    asof=asof or started
    db=connect(path)
    groups=[]
    try:
        db.execute("BEGIN IMMEDIATE")
        groups=db.execute("SELECT DISTINCT provider,reference FROM events").fetchall()
        count=sum(refresh(db,*g,asof,anomaly) for g in groups)
        run_id=record_attempt(db,"sweep",actor,started,"accepted",count=len(groups),cases=count)
        audit(db,actor,"sweep",groups=len(groups),new_cases=count,run_id=run_id)
        db.commit()
        return {"groups":len(groups),"new_cases":count,"run_id":run_id}
    except Exception:
        db.rollback()
        failed_attempt(path,"sweep",actor,started,None,len(groups),"internal_failure")
        raise
    finally:
        db.close()


def pipeline_status(path, limit=100):
    db=connect(path)
    try:
        metrics=dict(db.execute("""SELECT count(*) attempts,
          coalesce(sum(status='accepted'),0) accepted,
          coalesce(sum(status='rejected'),0) rejected,
          coalesce(sum(inserted),0) inserted,
          coalesce(sum(replays),0) replays,
          max(CASE WHEN status='accepted' AND kind='ingest' THEN finished_at END) last_ingest,
          max(CASE WHEN status='accepted' AND kind='sweep' THEN finished_at END) last_sweep
          FROM pipeline_attempts""").fetchone())
        return {"metrics":metrics,"attempts":[dict(r) for r in db.execute(
            "SELECT * FROM pipeline_attempts ORDER BY id DESC LIMIT ?",(limit,))]}
    finally:
        db.close()


def transition(path, cid, user, role, action, note, revision):
    if type(revision) is not int or not isinstance(note, str) or not 5 <= len(note.strip()) <= 1000:
        raise ValueError("Current revision and note (5–1000 characters) required")
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        c = db.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone()
        if not c:
            raise LookupError("Case not found")
        if c["revision"] != revision:
            raise ValueError("Case changed; refresh before acting")
        state, owner = c["status"], c["owner"]
        if action == "claim" and role == "analyst" and state == "open":
            state, owner = "investigating", user
        elif action == "submit" and role == "analyst" and state == "investigating" and owner == user:
            state = "review"
        elif action in {"close", "return"} and role == "reviewer" and state == "review" and owner != user:
            state = "closed" if action == "close" else "investigating"
        else:
            raise PermissionError("Action is not allowed for this role or case state")
        db.execute("UPDATE cases SET status=?,owner=?,updated_at=?,revision=revision+1 WHERE id=?",
                   (state, owner, stamp(now()), cid))
        audit(db, user, action, cid, note=note.strip(), status=state)
        db.commit()
        return {"id": cid, "status": state, "revision": revision+1}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def snapshot(path, status=None, search=None):
    db = connect(path)
    try:
        summary = dict(db.execute("SELECT count(*) events, count(DISTINCT source) sources FROM events").fetchone())
        summary.update(dict(db.execute("""
          WITH grouped AS (
            SELECT provider,reference,
              sum(source='ledger') l, sum(source='provider') p,
              max(CASE WHEN source='ledger' THEN json_extract(payload,'$.amount_minor') END) la,
              max(CASE WHEN source='provider' THEN json_extract(payload,'$.amount_minor') END) pa,
              max(CASE WHEN source='ledger' THEN json_extract(payload,'$.status') END) ls,
              max(CASE WHEN source='provider' THEN json_extract(payload,'$.status') END) ps
            FROM events WHERE source IN ('ledger','provider') GROUP BY provider,reference
          )
          SELECT count(*) reconciliation_groups,
            coalesce(sum(l=1 AND p=1 AND la=pa AND ls=ps),0) matched_groups,
            coalesce(sum(l>1 OR p>1),0) ambiguous_groups,
            coalesce(sum(l=0 OR p=0),0) unmatched_groups
          FROM grouped""").fetchone()))
        summary.update(dict(db.execute("""SELECT count(*) cases,
          coalesce(sum(status!='closed'),0) open_cases,
          coalesce(sum(status!='closed' AND severity='high'),0) high_cases,
          coalesce(sum(status='review'),0) review_cases FROM cases""").fetchone()))
        filters, args = [], []
        if status:
            filters.append("status=?"); args.append(status)
        if search:
            filters.append("(id LIKE ? OR reference LIKE ? OR provider LIKE ?)")
            args.extend(["%"+search+"%"]*3)
        where = " WHERE " + " AND ".join(filters) if filters else ""
        cases = [dict(r) for r in db.execute("SELECT * FROM cases"+where+" ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, updated_at DESC, id LIMIT 200", args)]
        for c in cases:
            c["title"] = RULES[c["rule"]][0]
            c["evidence"] = json.loads(c["evidence"])
        by_rule = [dict(r) for r in db.execute("SELECT rule,count(*) count FROM cases WHERE status!='closed' GROUP BY rule ORDER BY count DESC")]
        by_source = [dict(r) for r in db.execute("SELECT source,count(*) count FROM events GROUP BY source")]
        return {"summary": summary, "cases": cases, "by_rule": by_rule, "by_source": by_source}
    finally:
        db.close()


def case_detail(path, cid):
    db = connect(path)
    try:
        row = db.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone()
        if not row:
            raise LookupError("Case not found")
        c = dict(row)
        c["title"] = RULES[c["rule"]][0]
        c["evidence"] = json.loads(c["evidence"])
        related = [json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE provider=? AND reference=? ORDER BY timestamp,event_id", (c["provider"], c["reference"]))]
        history = [dict(r) for r in db.execute("SELECT * FROM audit WHERE case_id=? ORDER BY id", (cid,))]
        for a in history:
            a["details"] = json.loads(a["details"])
        return {"case": c, "events": related, "history": history}
    finally:
        db.close()


def audit_log(path):
    db = connect(path)
    try:
        return [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 200")]
    finally:
        db.close()
