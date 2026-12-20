# Sentinel — transaction data source guide (v0.4)

## Where the data comes from

The public demo uses 263 generated events across 120 fictional references. The independent research uses simulated payment attempts. The private application also accepts authorized exports, JSON events, mocked-fixture-tested Paystack/Zendesk sandbox adapters, and now document upload or a read-only normalized SQL source. No company database is connected by default.

## 1. Start the private pilot (no synthetic seed)

From the repository, with Python 3.11 or 3.12:

```powershell
pip install -r requirements-ops.txt
python -m sentinel_ops --private
```

Open http://127.0.0.1:8080. Copy the terminal's ingest token into the sign-in page, choose **Data ingestion**, and use **Upload a transaction document** or **Read-only database source**. The private destination file defaults to data/sentinel_ops_private.sqlite3, separate from the fictional demo. Tokens rotate on restart. Keep the app loopback-only; use only authorized, pseudonymized test data. Do not paste employer credentials or payment records into public services or commit them to GitHub.

## 2. Upload CSV, Excel, or PDF

1. Choose a CSV (UTF-8), a single-sheet XLSX without formulas, or a text PDF with a consistent bordered transaction table. Maximum file size 1 MB, 1,000 rows, 50 columns and 20 PDF pages.
2. Click **Inspect columns**. Map event ID, reference, timestamp, amount and either map or explicitly set source, provider, status and currency. Map actor/approval identifiers only for applicable events.
3. Choose amount units (minor units or KES shillings), date format and timezone (if no offset is present). Use unique source-prefixed immutable event IDs.
4. Click **Validate and preview**. Review the reported count and sample rows; confirm against the source before clicking **Confirm import**. The import must match the preview digest. Exact replays are skipped; conflicting IDs reject the batch.
5. Sign out and use the analyst token to inspect exceptions; use the reviewer token for disposition.

Example test CSV (fictional, minor units):

```csv
event_id,source,provider,reference,timestamp,status,amount_minor,currency
BANK-001,provider,DemoBank,REF-001,2020-01-01T09:00:00+03:00,approved,420050,KES
LEDGER-001,ledger,DemoBank,REF-001,2020-01-01T09:00:00+03:00,approved,420050,KES
```

This is KES 4,200.50 on each side. Reconciliation joins provider plus reference, comparing ledger against provider. A statement alone does not prove missing money; unmatched signals need supporting records and analyst judgment. Pilot supports KES only, positive financial amounts, canonical status values and one final snapshot per side per reference. Signed debit/credit amounts, mixed currencies, multiple Excel sheets, scanned images and arbitrary bank/M-Pesa PDF layouts require separate approved mapping or preprocessing; no OCR is included. Do not guess statuses or map sensitive personal data.

## 3. Connect PostgreSQL

Ask the organization's database owner for an approved test database or read replica, a dedicated SELECT-only service account and a sanitized normalized view. The database must be network-reachable from the Sentinel host. PostgreSQL is the external source; the application's separate local SQLite file stores validated events and cases.

The approved view must expose:

| Column | Type / requirement |
|---|---|
| sequence_id | positive bigint, unique, strictly increasing in committed visibility order |
| event_id | globally unique immutable text identifier |
| source | ledger, provider, support or staff |
| provider / reference | pseudonymous text reconciliation keys |
| timestamp | timezone-aware timestamptz or ISO timestamp with offset |
| status | approved, failed, pending (ledger/provider); complaint (support); adjustment (staff) |
| amount_minor | integer KES cents; positive for financial events |
| currency | KES |
| actor_id / approval_reference | nullable text; actor_id required for staff adjustments |

The database owner must guarantee **append-only final snapshots, uniqueness and committed sequence ordering**; a normal serial/identity alone does not guarantee commit order. Do not point this pilot at a mutable transaction table. Late sequence insertion or source changes may be missed; a production CDC integration requires separate engineering.

Set these server-side environment variables in PowerShell (replace placeholders locally using a secrets manager; never commit a real DSN):

```powershell
$env:SENTINEL_SOURCE_DB_KIND = "postgresql"
$env:SENTINEL_SOURCE_DB_DSN = "postgresql://readonly_user:PASSWORD@HOST:5432/DB?sslmode=verify-full"
$env:SENTINEL_SOURCE_DB_VIEW = "reporting.sentinel_events"
$env:SENTINEL_SOURCE_DB_ID = "authorized-test-feed"
python -m sentinel_ops --private
```

Use a TLS certificate trusted by the client and the organization's approved network path. A connection test reads at most one eligible record; it is not proof that the entire view is valid. Click **Test connection**, then **Fetch new transactions**. Each fetch handles up to 500 rows, validates them, and records a checkpoint only after successful destination ingestion. Repeat to drain the backlog. Do not reuse a source ID for a different origin. The connector never updates the upstream database.

Optional near-real-time polling (another terminal with the same source environment variables; same destination path):

```powershell
python -m sentinel_ops.database_source --db data/sentinel_ops_private.sqlite3 --interval 30
```

This polls every 30 seconds; it is not streaming or CDC. Stop with Ctrl+C. Keep one runner per source. For local fixtures, a SQLite source can be configured by setting kind to sqlite and DSN to the path of a separate database. Use the same normalized view contract.

## Verification and remaining boundaries

Automated tests use synthetic CSV, Excel, PDF, SQLite fixtures and an optional disposable PostgreSQL service in CI. A live organization connection has not been authorized or verified. This is an operational pilot: access governance, encryption at rest, privacy approval, mapping validation, lifecycle versioning, monitoring and independent security review are required before real financial use. The public site remains fictional and does not expose this private upload/database interface.
