# Sentinel Operations — local pilot

## Business objective

Consolidate payment reconciliation exceptions and internal financial control alerts into one traceable investigation queue. The existing four-stage cost-sensitive ML research remains independent and reproducible. This application is **not** a production fraud verdict engine, employee surveillance tool, payment processor, or measured savings claim.

## Run the fictional demonstration

Use Python 3.11 or 3.12 in a dedicated virtual environment.

```bash
pip install -r requirements-ops.txt
python -m sentinel_ops
```

Open http://127.0.0.1:8080. The terminal prints separate, randomly generated tokens for analyst, reviewer, auditor and ingest roles. Use one at a time; sign out to switch. Data persists in `data/sentinel_ops_demo.sqlite3`. Tokens rotate on restart and are not stored in SQLite. Use a fresh database via `--db data/another_demo.sqlite3` to restart the demonstration, or specify `--port 8081`.

The seeded fixture creates 120 fictional payment references across four sources; the expected deterministic result is 263 source events, 79 exactly matching reference groups and 62 review signals (including five demo amount anomaly signals). These are generated scenarios, not accuracy or savings metrics. Open cases can overlap on a reference. A closed case does not prove fraud or authorize any financial action.

### Case workflow

1. Sign in as the **analyst**. Search a case or open it from the risk queue. Review original pseudonymous source events and evidence IDs.
2. Claim the case with an investigation note. Submit it for review with a resolution proposal and evidence.
3. Sign in as the separate **reviewer**. Review the evidence and notes; close or return the case with a reason. Closing records disposition only.
4. As **auditor**, inspect the append-only-in-application audit view. CSV exports contain up to 200 unfiltered ordered cases, not a full archival extraction.
5. As **ingest**, load batches, seed the fictional demo, or check overdue records. This role cannot browse cases.

The server enforces role permissions and case revision checks. New evidence reopens a case and removes the prior assignment; cleared signals await human disposition rather than silently closing cases. A signal cleared during review returns to the open queue.

## Architecture

```text
Generic source exports (CSV / JSONL) or authorized HTTP event client
    -> validation and canonicalization
    -> transactional SQLite event store (immutable normalized payload per event ID)
    -> source-group reconciliation and rule evaluation
    -> stable investigation case + audit entries
    -> FastAPI read/action endpoints
    -> role-restricted local investigation dashboard
```

All changes are transactional per batch. The new [monitored pipeline runner](PIPELINE_OPERATIONS.md) validates complete files, records replay/rejection outcomes and provides batch monitoring for authorized operators. Same event ID and canonical payload is a replay; same ID and different content fails the entire batch. A sweep checks all reference groups for overdue missing counterpart records. Ingestion evaluates affected groups immediately. The monitored inbox runner can poll at a configured interval; schedule or supervise it externally for unattended execution. CSV/JSONL chunks commit independently; repeat the file to safely replay earlier chunks if a later chunk fails.

## Normalized source contract

Fields are intentionally minimal. **Only synthetic or authorized pseudonymized exports should be used; the pilot is not cleared for live records.** Integrations must use an organization's approved read-only APIs or exports. No proprietary Taurus, Apex or Avaya APIs are implemented. Optional Paystack and Zendesk sandbox snapshot adapters are described in [the integration guide](INTEGRATIONS.md); they have fixture tests only.

| Field | Definition |
|---|---|
| event_id | Globally unique immutable source record identifier; use a source-prefixed ID |
| source | ledger, provider, support, staff |
| provider | Pseudonymous provider key |
| reference | Pseudonymous transaction reference; provider + reference is the reconciliation key |
| timestamp | ISO-8601 timestamp with offset; normalized to UTC seconds |
| status | ledger/provider: approved, failed, pending; support: complaint; staff: adjustment |
| amount_minor | Integer KES cents; positive for financial events; optional zero for support |
| currency | KES only in this pilot |
| actor_id | Pseudonymous staff identifier required on staff adjustments |
| approval_reference | Optional approval evidence ID on staff adjustments; presence is not validation |

Ledger and provider adapters must export **one final snapshot record per reference per side**, not successive lifecycle updates. Distinct final records trigger duplicate signals; a production connector requires explicit lifecycle versioning and signed source provenance. No names, email addresses, device IDs, card numbers, account numbers or raw call/ticket contents are accepted.

Example payload:

```json
[
  {"event_id":"DEMO-L-101","source":"ledger","provider":"DemoBank","reference":"DEMO-101","timestamp":"2026-12-19T08:00:00Z","status":"approved","amount_minor":420000,"currency":"KES"},
  {"event_id":"DEMO-P-101","source":"provider","provider":"DemoBank","reference":"DEMO-101","timestamp":"2026-12-19T08:05:00Z","status":"failed","amount_minor":420000,"currency":"KES"}
]
```

Use the current date or a past date for examples. The ingest API rejects timestamps more than five minutes in the future.

```bash
# Set SENTINEL_INGEST_TOKEN to your own generated ingestion token.
python -m sentinel_ops.loader example.csv example.jsonl --sweep
```

Schedule this command with a trusted scheduler on an authorized local host. Do not commit secrets, input exports or database files. The independent `data/*.sqlite3` ignore rule already covers the default file; WAL/SHM files are also ignored by the updated Git ignore.

## Signal catalogue

- Duplicate ledger/provider records: more than one record for the same provider and reference on a side. No ambiguous records are silently summed.
- Amount mismatch: unequal integer cents for exactly one ledger and provider row.
- Status mismatch: inconsistent final statuses for exactly one ledger and provider row.
- Missing provider/ledger: approved event older than 24 hours with the counterpart absent.
- Adjustment lacking approval reference: staff adjustment without recorded approval evidence. Does not independently verify a referenced approval.
- Repeated complaints: at least three complaint events against the same provider/reference.
- Amount anomaly: demo-only Isolation Forest trained on a reproducible independent fictional amount distribution; low-risk review signal only. Not a calibrated fraud probability.

Reconciliation coverage counts reference groups having exactly one record on each side with matching status and amount. It is not an approval rate or a monetary settlement reconciliation certification. Group categories may overlap. The current pilot does not implement refunds/chargebacks, device-based account takeover detection, ongoing staff behavioral profiling, currency conversion, settlement batching, external notification delivery or Kafka/Airflow.

## Validation and security boundary

```bash
python -m unittest discover -s tests_ops -v
node --check sentinel_ops/static/app.js
```

Separate CI covers the operational pilot; historical research tests remain unchanged. The local pilot uses SQLite and externally supplied bearer credentials; the owner of the host has database access. Application audit is not tamper-proof against host administrators. No credentials are included in the repository. No public demo is deployed.

Before live enterprise use: obtain source-system permissions and data protection approval; implement SSO/MFA and account lifecycle, tenant-level access controls, TLS, rate limits and request-size enforcement at the gateway, secret management, encrypted storage/backup, signed provenance and immutable external audit, durable event transport with retry/dead-letter queues, transactional alert delivery, privacy retention and deletion, reconciliation SLAs, calibrated live labels and independent validation, and load/incident testing. Treat all signals as leads for authorized staff, never as automated disciplinary or payment decisions.

## Roadmap

1. Pilot (implemented): synthetic source events, idempotent ingest, reconciliation, explainable queue, case assignment/review, audit, exports, experimental amount anomaly.
2. Integration proof: fixture-tested Paystack and Zendesk sandbox adapters are implemented; validate against **authorized** test accounts, then implement lifecycle-aware mapping, scheduler and health metrics.
3. Controlled production: PostgreSQL, broker/scheduler (e.g., Kafka/Airflow if throughput warrants), organizational identity, tenant isolation, calibrated fraud models, resilience and compliance review.
4. Business evaluation: measure reviewed case precision/recall, investigation time, reconciliation coverage, false positives and actual handling costs against the team's baseline.

### Optional local Docker packaging

Build with `docker build -f Dockerfile.ops -t sentinel-ops .`. Provide `SENTINEL_USERS` via a private external environment file (JSON object keyed by username, each with a unique random token of at least 32 characters and a role of analyst, reviewer, auditor or ingest). Set `SENTINEL_DEMO=1` only for fictional data. Use the local-only host mapping `docker run --rm --env-file /path/to/private.env -p 127.0.0.1:8080:8080 -v sentinel-ops-data:/app/data sentinel-ops`. Seed from the ingest page. Container build has not been executed in this environment.
