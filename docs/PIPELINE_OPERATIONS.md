# Monitored data ingestion (v0.3)

The monitored runner turns normalized test snapshots into a repeatable operational ingestion workflow. It reduces manual file loading and provides batch-level evidence for operators; it is not a licensed or production-validated financial processor.

## Run locally

Start the Sentinel pilot in one terminal:

```bash
pip install -r requirements-ops.txt
python -m sentinel_ops
```

Create a private inbox and a separate private receipt directory. Set `SENTINEL_INGEST_TOKEN` in the environment of a second terminal to the current local ingest credential. Do not share or commit it.

```bash
mkdir -p data/inbox data/receipts
python -m sentinel_ops.inbox --inbox data/inbox --receipts data/receipts
```

To poll every minute, run the same command with `--interval 60`. Stop with Ctrl+C. No external schedule has been activated. Use a supervised service or approved internal scheduler for long-running use.

Generate normalized snapshots using the sandbox connector guide, then atomically rename complete files into the inbox. The runner accepts CSV or JSONL (1–1,000 events, maximum 1 MB), validates the entire file before submitting and calls the overdue sweep after each scan. The local API validates at most 1,000 events in a batch. A content digest + format determines whether a previously accepted or rejected file is skipped; identical accepted snapshot imports remain replay-safe on the backend as well. If a response fails or is lost, the next scan retries; duplicate immutable event IDs cannot be posted twice. Rejected inputs must be investigated and corrected into a new file; never edit source evidence to evade validation. Oversize and unreadable files remain observable each scan and are not checkpointed.

Receipts retain a hash, outcome, UTC time, counters or sanitized error code; no raw file payload or credentials. Files are retained in the private inbox, not deleted. The receipt store is local to a particular database/origin: use a new receipt directory if changing databases. Multiple runners may cause redundant attempts; the API is idempotent so use one runner per inbox where possible.

## Operational monitoring

The local ingest and auditor pages now include pipeline attempt history and counters. The authorized endpoint GET /api/pipeline returns the most recent 100 attempts and all-time counts. The engine stores:

- Accepted and rejected batch attempts with timestamps.
- An order-independent canonical batch fingerprint, when validation can produce one.
- Inserted/replayed event and new-case counts.
- Sanitized rejection code.
- Latest successful ingest and overdue sweep.

Successful run records commit with the transaction; if a conflict invalidates a batch the application rolls back the events and separately records the rejection. Failures before the API (bad files, connectivity, request parsing) may appear only in inbox receipts or gateway logs, not in server attempts. Storage failure can prevent logging; external health and observability remain a production requirement. Existing historical data is not retroactively assigned run IDs.

The public demo's **Data ingestion observer** role shows a reproducible synthetic run history: 263 inserted, 263 replayed, one rejected changed event and a successful sweep. This demonstrates integrity, not measured fraud performance or a live connection.

## Validation

```bash
python -m unittest discover -s tests_ops -v
python -m demo_site.generate_fixture
node tests_ops/test_public_demo.cjs
node --check sentinel_ops/static/app.js
```

Use authorized test accounts only. Remote endpoint configuration requires HTTPS; local HTTP is allowed only for loopback. The polling runner does not follow redirects with a credential. The API remains a local single-workspace SQLite pilot; complete enterprise authorization, gateway limits, lifecycle corrections, alert delivery, backup/retention, deployment and load testing still require controlled validation.
