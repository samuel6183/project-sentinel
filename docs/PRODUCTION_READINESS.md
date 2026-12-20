# Production readiness and release guide

## Understand the environments
| Stage | Purpose | Evidence needed |
|---|---|---|
| Local learning | Run notebooks and synthetic examples | All cells execute and assertions pass |
| Automated test | CI on every change | Independent clean runner succeeds |
| Staging | Production-like isolated dependencies, controlled data | Integration, authorization, recovery, load and user acceptance |
| Production | Authorized users and real approved data | Signed release decision, verified deployment, monitoring and rollback |

A green test is necessary, not sufficient. Production requires real infrastructure, owners, permission, privacy and security checks, documented service limits and a rollback. The notebook neither deploys nor grants production access. Never put secrets or private data into source control. The application owner sets and records concrete acceptance thresholds; without measurements or authorization the gate remains open.

## Current boundary
Operational pilot and public fictional demo; production PostgreSQL integration has not been validated with a real organization's account.

## Project-specific promotion steps
1. Run `python -m unittest discover -s tests_ops -v`; run the original research tests separately with its own requirements.
2. Start an isolated private instance via `python -m sentinel_ops --private`; confirm test DB only and generated role tokens. Load a pseudonymized export; compare row count, settlement totals, replay, conflict rejection, source labels and case disposition.
3. Configure a dedicated TLS-protected SELECT-only PostgreSQL service account and approved normalized committed-sequence view using docs/DATA_SOURCES.md. Never reuse demo database, real DSN, or keys in the public site.
4. Stage API/UI behind authenticated approved network access; add organization identity, audited per-role permissions, secure secret storage, credential rotation, encrypted backups, retention and privacy sign-off. Validate document mapping and false-alert workload with operations users.
5. Begin shadow-mode read-only ingestion; compare against source reconciliation for an approved observation period. No payment initiation or production fraud verdict. Escalate missing/ambiguous records to human review.

## Monitoring and rollback
Batch lag, schema rejects, duplicate conflicts, cursor progress, counts and total amounts per source, alert backlog and closure quality. Stop polling on source mismatch or security incident. Restore destination from encrypted backup and reprocess approved immutable events; never mutate upstream sources.

## Release sign-off (not yet granted by this guide)
- [ ] Data owner and use authorization
- [ ] Dependency and deployment review
- [ ] Isolated integration and failure-path acceptance
- [ ] Security and privacy assessment proportional to system risk
- [ ] Backup and restoration tested
- [ ] Monitoring, alert owner and rollback instructions tested
- [ ] Staging evidence recorded, production owner approves exact version
