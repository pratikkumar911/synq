from psycopg.types.json import Jsonb

from .db import get_pool

BUSINESS = ("operation", "supplier", "visibility", "excerpt")


class Conflict(Exception):
    def __init__(self, code: str):
        self.code = code


class _Race(Exception):
    """Another transaction inserted the same event_id first; redo from the top."""


def _business(payload: dict) -> dict:
    return {k: payload.get(k) for k in BUSINESS}


def ingest(company: str, event: dict) -> str:
    for _ in range(3):
        try:
            return _ingest_once(company, event)
        except _Race:
            continue
    raise RuntimeError("could not settle event after retries")


def _ingest_once(company: str, event: dict) -> str:
    doc_id, rev = event["document_id"], event["revision"]
    # One transaction: event row + document row commit together or not at all.
    with get_pool().connection() as conn:
        # Serialise writers per document. Transaction-scoped, so it works behind
        # a transaction-mode pooler (no session state).
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{company}/{doc_id}",)
        )

        existing = conn.execute(
            "SELECT payload FROM events WHERE company = %s AND event_id = %s",
            (company, event["event_id"]),
        ).fetchone()
        if existing:
            if existing["payload"] == event:  # jsonb/dict equality ignores key order
                return "retry"
            raise Conflict("event_id_conflict")

        same_rev = conn.execute(
            "SELECT payload FROM events WHERE company = %s AND document_id = %s AND revision = %s LIMIT 1",
            (company, doc_id, rev),
        ).fetchone()
        if same_rev:
            if _business(same_rev["payload"]) != _business(event):
                raise Conflict("revision_conflict")  # even if that revision is stale
            status = "duplicate_revision"
        else:
            current = conn.execute(
                "SELECT revision FROM documents WHERE company = %s AND document_id = %s",
                (company, doc_id),
            ).fetchone()
            if current is None or rev > current["revision"]:
                withdrawn = event["operation"] == "withdraw"
                conn.execute(
                    """
                    INSERT INTO documents (company, document_id, revision, withdrawn, supplier, visibility, excerpt)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (company, document_id) DO UPDATE SET
                        revision = EXCLUDED.revision, withdrawn = EXCLUDED.withdrawn,
                        supplier = EXCLUDED.supplier, visibility = EXCLUDED.visibility,
                        excerpt = EXCLUDED.excerpt
                    """,
                    (company, doc_id, rev, withdrawn, event.get("supplier"),
                     event.get("visibility"), event.get("excerpt")),
                )
                status = "applied"
            else:
                status = "stale"

        inserted = conn.execute(
            """
            INSERT INTO events (company, event_id, document_id, revision, status, payload)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (company, event_id) DO NOTHING RETURNING 1
            """,
            (company, event["event_id"], doc_id, rev, status, Jsonb(event)),
        ).fetchone()
        if not inserted:
            raise _Race()  # rolls back the document change too
        return status
