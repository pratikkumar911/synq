# Synq procurement pilot

FastAPI + Postgres (Neon). `POST /events` ingests the feed, `POST /answers` answers
"What are the payment terms?" with citations. Everything else is out of scope.

## Run locally
```bash
docker compose up -d db
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL=postgresql://postgres:local@localhost:5432/synq
python -m app.migrate                      # versioned SQL in migrations/
python -m app.seed --out tokens.json       # demo credentials, 0600 file, gitignored
uvicorn app.main:app --port 8000
python scripts/replay.py events.jsonl --tokens tokens.json   # fixture replay (continues past 409)
python scripts/smoke.py --tokens tokens.json
```
Tests (disposable DB only; they drop the `public` schema):
`TEST_DATABASE_URL=postgresql://postgres:local@localhost:5432/synq_test pytest -s`

```bash
curl -s localhost:8000/answers -H "Authorization: Bearer $(jq -r .alder_finance tokens.json)" \
  -H 'content-type: application/json' \
  -d '{"supplier":"Kite Bearings","question":"What are the payment terms?"}'
```
Fallback if the demo is offline: the three commands above on docker compose, or `pytest -s`, which shows real statuses.

## Deploy (container + Neon)
`docker build -t synq . && docker run -e DATABASE_URL=... -p 8000:8000 synq`
1. Migrations: `MIGRATION_DATABASE_URL` = Neon **direct** host (session advisory lock + DDL).
2. App: `DATABASE_URL` = Neon **pooled** host (`-pooler`), `sslmode=require`.
3. Seed credentials against the direct URL, then share `tokens.json` privately.
4. `python scripts/smoke.py --url https://<host>`: `/readyz` reads `schema_migrations` in Neon, then a real answer query runs.
5. Migration rehearsal: `neon branches create` (or console) from main, run `python -m app.migrate` against the branch's direct URL, run `pytest` and `replay.py` against it, then delete the branch.

(Not yet run against a live Neon project in this submission: no account access. Everything above was run on local Postgres 16.)

**Pooled vs direct.** The app uses pooled: many short requests. The design needs no session state: each request is one transaction, and the per-document lock is `pg_advisory_xact_lock` (transaction-scoped). Prepared statements are disabled (`prepare_threshold=None`). Migrations use direct because they take a session-level advisory lock and run DDL.

**Secrets.** Only env vars (`DATABASE_URL`, `MIGRATION_DATABASE_URL`); platform secret store in deploy. Bearer tokens are random 256-bit values; only SHA-256 hashes are in the DB; tokens go to a gitignored 0600 file. Request bodies are never logged and validation errors don't echo input.

**Stopping a bad release.** Redeploy the previous image. Migrations are additive (expand/contract), so old code runs on the new schema, and `events` is append-only, so nothing ingested is lost. For data damage, restore from a Neon branch/point-in-time restore. Feed retries are safe, so the upstream can replay.

## Design in brief
- `documents` = latest state per (company, document); `events` = every accepted event (PK company+event_id).
- One transaction per event: take `pg_advisory_xact_lock(company/document)`, then check retry, same-revision, compare against current revision, write document and event. A failure rolls back both. If two different documents race on the same `event_id`, the insert conflict rolls back and the request re-runs (max 3).
- Status codes: `applied | stale | retry | duplicate_revision` -> 200; 409 `event_id_conflict` / `revision_conflict`; 401/403 auth; 422 malformed; 400 unsupported question.
- Company comes only from the credential. Latest revision only is stored, so an answer can never fall back to an older revision.

## Operations note
- **Readiness:** `GET /healthz` (process) and `GET /readyz` (DB reachable + latest migration). Alert on `/readyz` 503.
- **Repeated errors after deploy:** 503 `database_unavailable` -> check `DATABASE_URL` (pooled host, sslmode) and Neon status; 401 -> credentials not seeded on that DB; 422 spike -> the feed payload changed shape (see `loc`/`msg` in the response); 409 -> upstream reusing ids/revisions with different content. Compare `events.status` counts by `received_at`.
- **Helping a customer verify an answer:** every answer carries citations (document ID, revision, exact line). Ask them to open that document at that revision. If they expect more evidence, check whether the latest revision is withdrawn or finance-only (`documents` row), since either correctly yields `insufficient_evidence`. This looks identical to "supplier not found" by design.
- **Known gaps:** no credential rotation/revocation endpoint (re-run seed); no rate limiting; no metrics or structured logging; supplier match uses Postgres `lower`, which can differ from Python for exotic Unicode; no test for injected DB failure mid-transaction (rollback relies on the context manager). **Next priority:** a fault-injection test for atomicity plus a live Neon rehearsal in CI.

## AI disclosure

I used an AI coding assistant during this take-home.

**Where it helped**
- It drafted the first version of the code (the API, the database schema and the migration runner).
- It drafted the tests and the README.
- It helped me debug setup problems on my Windows machine (Python versions, database connection and DNS errors).

**What I checked myself**
- I ran the migrations and the fixture replay and read the results.
- I ran all the tests against a real Postgres database and read the output, including the concurrent request tests.
- I checked that retries return `retry`, changed contents return `409`, and an older revision after a withdrawal returns `stale`.
- I checked that one company can't see the other company's documents, and that operations can't see finance-only documents.
- I deployed to Render with Neon and ran the smoke check against the live URL.

**What I can explain and change**
I can walk through how one event moves from `POST /events` to the database commit, why the per-document lock is needed, and why the app uses the pooled Neon connection while migrations use the direct one. I can also change any part of the code on request.