"""Local pilot API. No real provider credentials, payment actions or automated fraud verdicts."""
import csv
import hmac
import io
import json
import os
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from . import engine
from .demo import demo_events, demo_anomaly

ROLES = {"analyst", "reviewer", "auditor", "ingest"}

def load_users():
    raw = os.environ.get("SENTINEL_USERS", "{}")
    users = json.loads(raw)
    if not isinstance(users, dict):
        raise ValueError("SENTINEL_USERS must be an object")
    seen = set()
    for name, config in users.items():
        engine.identifier(name, "user")
        if not isinstance(config, dict) or config.get("role") not in ROLES:
            raise ValueError("Invalid user role")
        token = config.get("token")
        if not isinstance(token, str) or len(token) < 32 or token in seen:
            raise ValueError("Distinct tokens of at least 32 characters required")
        seen.add(token)
    return users

def create_app(path=None, users=None, demo=False):
    path = Path(path or os.environ.get("SENTINEL_DB", "data/sentinel_ops.sqlite3"))
    users = load_users() if users is None else users
    app = FastAPI(title="Sentinel Operations", version="0.3.0", docs_url=None, redoc_url=None)
    anomaly = demo_anomaly if demo else None
    static = Path(__file__).parent / "static"
    app.mount("/assets", StaticFiles(directory=static), name="assets")

    def identity(auth, allowed):
        if not auth or not auth.startswith("Bearer "):
            raise HTTPException(401, "Authentication required")
        token = auth[7:]
        for user, config in users.items():
            if hmac.compare_digest(config["token"].encode(), token.encode()):
                if config["role"] not in allowed:
                    raise HTTPException(403, "Role not permitted")
                return user, config["role"]
        raise HTTPException(401, "Invalid credentials")

    read_roles = {"analyst", "reviewer", "auditor"}

    @app.middleware("http")
    async def security(request, call_next):
        if request.method == "POST":
            try:
                if int(request.headers.get("content-length", "0")) > 2_000_000:
                    return Response("Payload too large", status_code=413)
            except ValueError:
                return Response("Invalid content length", status_code=400)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(static/"index.html")

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": "synthetic-demo" if demo else "local-pilot"}

    @app.get("/api/pipeline")
    def pipeline(authorization: str | None = Header(default=None)):
        identity(authorization, {"ingest","auditor"})
        return engine.pipeline_status(path)

    @app.get("/api/me")
    def me(authorization: str | None = Header(default=None)):
        name, role = identity(authorization, ROLES)
        return {"name": name, "role": role, "demo": demo}

    @app.get("/api/overview")
    def overview(status: str | None = None, search: str | None = None, authorization: str | None = Header(default=None)):
        identity(authorization, read_roles)
        if status and status not in {"open", "investigating", "review", "closed"}:
            raise HTTPException(422, "Unknown case status")
        return engine.snapshot(path, status, search[:100] if search else None)

    @app.post("/api/events")
    def events(rows: list[dict], authorization: str | None = Header(default=None)):
        user, _ = identity(authorization, {"ingest"})
        try:
            return engine.ingest(path, rows, user, anomaly)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/sweep")
    def sweep(authorization: str | None = Header(default=None)):
        user, _ = identity(authorization, {"ingest"})
        return engine.sweep(path, user, anomaly)

    @app.post("/api/demo")
    def seed(authorization: str | None = Header(default=None)):
        user, _ = identity(authorization, {"ingest"})
        if not demo:
            raise HTTPException(403, "Demo generator disabled")
        # Use fixed timestamps per database's first seed so replay remains idempotent.
        db = engine.connect(path)
        try:
            r = db.execute("SELECT timestamp FROM events WHERE event_id='DEMO-0000-L'").fetchone()
        finally:
            db.close()
        from datetime import datetime, timedelta
        asof = datetime.fromisoformat(r[0]) + timedelta(hours=48) if r else engine.now()
        return engine.ingest(path, demo_events(asof), user, anomaly)

    @app.get("/api/cases/{cid}")
    def detail(cid: str, authorization: str | None = Header(default=None)):
        identity(authorization, read_roles)
        try:
            return engine.case_detail(path, cid)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/cases/{cid}/action")
    def act(cid: str, body: dict, authorization: str | None = Header(default=None)):
        name, role = identity(authorization, {"analyst", "reviewer"})
        try:
            return engine.transition(path, cid, name, role, body.get("action"), body.get("note"), body.get("revision"))
        except (ValueError, PermissionError, LookupError) as exc:
            raise HTTPException(403 if isinstance(exc, PermissionError) else 404 if isinstance(exc, LookupError) else 409, str(exc)) from exc

    @app.get("/api/audit")
    def audit(authorization: str | None = Header(default=None)):
        identity(authorization, {"auditor"})
        return engine.audit_log(path)

    @app.get("/api/export")
    def export(authorization: str | None = Header(default=None)):
        identity(authorization, read_roles)
        rows = engine.snapshot(path)["cases"]
        out = io.StringIO()
        cols = ["id","title","provider","reference","severity","status","observed","owner","updated_at"]
        writer = csv.DictWriter(out, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition":"attachment; filename=sentinel-case-snapshot.csv"})

    return app


app = create_app(demo=os.environ.get("SENTINEL_DEMO") == "1")
