# Sandbox integrations and public demonstration

## Public demonstration

The browser-only demo in `demo_site/` reproduces the 263 fictional events and 62 cases from the backend's deterministic fixture. Role switching, claim, submit, return, close, audit and export demonstrate the workflow in browser session storage. They do not implement actual authentication or persist any enterprise data. No real source data should be uploaded to the public demo.

To reproduce:

```bash
pip install -r requirements-ops.txt
python -m demo_site.generate_fixture
python -m http.server 8090 --directory demo_site
```

Open http://127.0.0.1:8090, choose analyst, claim any case, submit it, switch roles to reviewer, and close or return it. Reset demo clears session-local changes.

## Authorized source connectors

Two read-only sandbox adapters are implemented for the same normalized event contract. They are fixture tested, not connected to a real account.

- Paystack: GET transaction listing with a fixed historical window; legacy documented `perPage`, `page` and `meta.pageCount`. Rejects any non-test domain or non-test key, accepts KES only, maps success and failed statuses, reports skipped unsupported statuses.
- Zendesk: GET ticket listing using cursor pagination. Explicitly confirm an authorized sandbox containing only synthetic data. The integration requires a configured transaction-reference custom field and the tag `sentinel_test_payment_complaint`; no ticket descriptions or customer data are written to output.
- Matching: shared private HMAC key maps the raw reference into a common pseudonymous key. Normalize the internal ledger export with `normalize_ledger` before ingesting it. Reconciliation is impossible without a compatible ledger record.
- Failure controls: bounded pages, no redirects, HTTPS fixed provider endpoints, sanitized errors, no output written when pulling fails; generated snapshot files do not overwrite existing files. Retry after addressing errors or narrow source scope. Raw payloads remain in memory during authorized reads and are not persisted by the adapter.

These are sandbox **snapshots**, not a production transaction-lifecycle or incremental CDC implementation. Stable source IDs ensure identical event replay, while changed final records require an explicit versioning/correction workflow before live use. Pagination is capped at 20 pages. A full Zendesk list may still expose ticket contents in memory; use only an isolated, synthetic test instance. No payment initialization, refund, transfer or Zendesk mutation endpoints are used.

## Run with your own sandbox credentials

Set these values privately in the local environment or trusted secret manager; do not paste credentials into a public repo or the demo. They must be obtained from the authorized respective test account. Never use employer credentials without permission.

- `SENTINEL_REFERENCE_KEY`: strong random secret (at least 32 characters); keep consistent across sources
- `PAYSTACK_TEST_SECRET`: test-mode secret beginning with `sk_test_`
- `ZENDESK_TEST_SUBDOMAIN`: dedicated test instance's subdomain
- `ZENDESK_TEST_BEARER`: authorized read-only OAuth access token
- `ZENDESK_REFERENCE_FIELD_ID`: numeric ID of the test payment reference custom field

```bash
python -m sentinel_ops.connectors paystack --confirm-test \
  --from 2026-12-01T00:00:00Z --to 2026-12-19T00:00:00Z --out data/paystack_test.jsonl
python -m sentinel_ops.connectors zendesk --confirm-test --out data/zendesk_test.jsonl
# Start local Sentinel, set SENTINEL_INGEST_TOKEN to the generated ingest-role token:
python -m sentinel_ops.loader data/paystack_test.jsonl data/zendesk_test.jsonl --sweep
```

Change the dates to the fixed sandbox window you intend to inspect. Reference values must match the source's reference custom field exactly. Keep snapshots, their HMAC key, and tokens outside the repository. The adapter output excludes user names, contact details, card data, support content and raw references.

## Verification

```bash
python -m unittest discover -s tests_ops -v
node --check demo_site/assets/app.js
```

Connector tests use HTTP transport fixtures, verify pagination, deny live Paystack records and check consistent pseudonymization and failure handling. No live credentials or real source data were accessed. The monitored inbox and batch-attempt history are documented in [Pipeline operations](PIPELINE_OPERATIONS.md).

API references (reviewed 20 Dec 2026):
- [Paystack Transactions API](https://docs-v2.paystack.com/api/transaction/)
- [Zendesk Tickets API](https://developer.zendesk.com/api-reference/ticketing/tickets/tickets/)
- [Zendesk cursor pagination](https://developer.zendesk.com/documentation/api-basics/pagination/paginating-through-lists-using-cursor-pagination/)
