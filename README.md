# Synq procurement pilot

FastAPI + Postgres (Neon). `POST /events` ingests the supplier-document feed and
`POST /answers` answers "What are the payment terms?" with citations.

## Run locally
Needs Python 3.12+ and any Postgres 16+ (local install or a Neon branch). Docker is optional (`docker compose up -d db`).

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

export DATABASE_URL=postgresql://postgres:<password>@localhost:5432/synq
# Windows PowerShell: $env:DATABASE_URL = "postgresql://postgres:<password>@localhost:5432/synq"

python -m app.migrate                       # versioned SQL in migrations/
python -m app.seed --out tokens.json        # demo credentials (gitignored)
uvicorn app.main:app --port 8000
```
In a second terminal:
```bash
python scripts/replay.py events.jsonl --tokens tokens.json   # fixture replay, continues past the intended 409
python scripts/smoke.py --tokens tokens.json
```
Example question:
```bash
curl -s localhost:8000/answers \
  -H "Authorization: Bearer <alder_finance token from tokens.json>" \
  -H "Content-Type: application/json" \
  -d '{"supplier":"Kite Bearings","question":"What are the payment terms?"}'
```
**If the demo is offline:** run locally against any Postgres (above), or run `pytest -s`, which shows the same statuses and final state.

## Tests
`pytest -s` needs `TEST_DATABASE_URL` pointing at a **disposable** database. The tests drop its `public` schema.
```bash
export TEST_DATABASE_URL=postgresql://postgres:<password>@localhost:5432/synq_test
# Windows PowerShell: $env:TEST_DATABASE_URL = "..."
pytest -s
```
| Requirement | Test |
| --- | --- |
| Higher-revision withdrawal, then a stale update | `test_feed.py::test_withdraw_then_stale_update_then_restore` |
| Retries and conflicting revisions | `test_feed.py::test_retries_and_conflicts` |
| Wrong company / wrong role | `test_answers.py::test_company_and_role_isolation`, `test_feed.py::test_auth_and_roles` |
| Concurrent requests on real Postgres | `test_concurrency.py` (same event x15, same revision with new IDs, 30 shuffled revisions) |
| Malformed input changes nothing | `test_feed.py::test_malformed_input_changes_nothing` |
| No fallback to older or withdrawn revisions | `test_answers.py::test_no_fallback_to_older_or_withdrawn_revision` |

## Deploy (container + Neon)
Built from the `Dockerfile` (Render builds it directly from the repo).

1. **Migrations:** `MIGRATION_DATABASE_URL` = Neon **direct** host. They take a session-level advisory lock and run DDL.
2. **App:** `DATABASE_URL` = Neon **pooled** host (`-pooler`), `sslmode=require`, set as a secret in the host's settings.
3. **Seed** credentials against the same database the deployed app uses, then share tokens privately.
4. **Smoke check:** `python scripts/smoke.py --url https://<host> --tokens <tokens file>`. `/readyz` reads `schema_migrations` in Neon, then a real answer query runs.
5. **Migration rehearsal:** create a Neon branch from main, run `python -m app.migrate` with the branch's direct URL, run `replay.py` and the smoke check against it, then delete the branch.

**Pooled vs direct.** The app uses pooled: many short requests. The design needs no session state: each request is one transaction, and the per-document lock is `pg_advisory_xact_lock` (transaction-scoped). Prepared statements are disabled (`prepare_threshold=None`) for the pooler. Migrations use direct because of the session-level lock and DDL.

**Secrets.** Environment variables only (`DATABASE_URL`, `MIGRATION_DATABASE_URL`); the host's secret store in deployment. Bearer tokens are random 256-bit values and only their SHA-256 hashes are in the database. Tokens are written to a gitignored file (owner-only permissions on macOS/Linux). Request bodies are never logged and validation errors don't echo input.

**Stopping a bad release.** Roll back to the previous deploy in Render's Deploys tab. No data is lost: migrations only add things, and `events` is append-only, so records ingested during the bad release stay. For data damage, restore from a Neon branch or point-in-time restore. The feed can safely resend events, since retries are recognised.

## Design in brief
- `documents` holds the latest state per (company, document). `events` records every accepted event (PK company + event_id).
- One transaction per event: take `pg_advisory_xact_lock(company/document)`, check for a retry, check same-revision, compare with the current revision, then write the document and event. A failure rolls back both. If two different documents race on the same `event_id`, the insert conflict rolls back and the request re-runs (max 3).
- Responses: `applied | stale | retry | duplicate_revision` -> 200; 409 `event_id_conflict` / `revision_conflict`; 401/403 auth; 422 malformed; 400 unsupported question.
- Company comes only from the credential. Only the latest revision is stored, so an answer can never fall back to an older one.

## Decision and test
- **Decision:** a per-document advisory lock instead of `SERIALIZABLE` or `SELECT ... FOR UPDATE`. A missing row can't be row-locked, and the duplicate-revision check reads other rows. Serialising per document is simple and works behind the pooler.
- **Test that would catch my mistake:** `test_new_ids_same_revision`. Without the lock, concurrent requests all see no prior event and all apply. The test expects exactly one `applied` and the rest `duplicate_revision` (or 409 for different contents).

## Operations note
- **Readiness:** `GET /healthz` (process is up) and `GET /readyz` (database reachable and migrated). Monitor `/readyz`; a 503 means the database is unreachable or unmigrated.
- **Repeated errors after a deploy:** 503 `database_unavailable` -> check `DATABASE_URL` (pooled host, `sslmode`) and Neon status. 401 -> credentials not seeded on that database. 422 spike -> the feed payload changed shape (see `loc`/`msg` in the response). 409 -> upstream is reusing IDs or revisions with different content. Compare `events.status` counts by `received_at`.
- **Helping a customer verify an answer:** every answer carries citations (document ID, revision, exact line). Ask them to open that document at that revision. If they expect more evidence, check whether the latest revision is withdrawn or finance-only (the `documents` row), since either correctly gives `insufficient_evidence`. This is identical to "supplier not found" by design.
- **Known gaps:** no credential rotation or revocation endpoint (re-run the seed); no rate limiting; no metrics or structured logging; supplier matching uses Postgres `lower`, which can differ from Python for exotic Unicode; no test that injects a database failure mid-transaction (rollback relies on the connection context manager).
- **Next priority:** a fault-injection test for atomicity, plus a Neon migration rehearsal in CI.

## Deployment evidence
**Live service:** https://<your-service>.onrender.com (Render, Docker, backed by Neon). The free tier sleeps when idle, so the first request can take up to a minute.

**Smoke check (reads Neon):**
```
python scripts/smoke.py --url https://<your-service>.onrender.com --tokens <tokens file>
```
**Fixture replay (last Alder event is the intended 409):**
```
python scripts/replay.py events.jsonl --url https://<your-service>.onrender.com --tokens <tokens file>
```
**Migration rehearsal (disposable Neon branch, deleted afterwards):**
```
python -m app.migrate
```
**Tests (real Postgres, concurrent requests):**
```
pytest -s
```
**Demo access:** tokens are shared privately and rotated after review.

## AI disclosure
I used an AI coding assistant during this take-home. A short video note accompanies this submission.

**Where it helped**
- It drafted the first version of the code (API, schema, migration runner), the tests and this README.
- It helped me debug setup problems on my Windows machine (Python versions, database connection, DNS).

**What I checked myself** (keep only what is true)
- I ran the migrations and the fixture replay and read the results.
- I ran all the tests against a real Postgres database and read the output, including the concurrent request tests.
- I checked that retries return `retry`, changed contents return `409`, and an older revision after a withdrawal returns `stale`.
- I checked that one company can't see another's documents and that operations can't see finance-only documents.
- I deployed to Render with Neon and ran the smoke check against the live URL.

I can explain how one event moves from `POST /events` to the database commit, why the per-document lock is needed, and why the app uses the pooled connection while migrations use the direct one.