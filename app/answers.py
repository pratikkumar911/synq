import re

from .db import get_pool

SUPPORTED_QUESTION = "what are the payment terms?"
TERMS_LINE = re.compile(r"Payment terms: net ([0-9]+) days\.")


def answer(company: str, role: str, supplier: str) -> dict:
    visible = ["operations", "finance"] if role == "finance" else ["operations"]
    # Only the latest revision of each document is stored, so there is no
    # older revision to fall back to. Withdrawn/inaccessible rows are filtered out here.
    with get_pool().connection() as conn:
        rows = conn.execute(
            """
            SELECT document_id, revision, excerpt FROM documents
            WHERE company = %s AND NOT withdrawn AND visibility = ANY(%s) AND supplier_key = %s
            ORDER BY document_id
            """,
            (company, visible, supplier.strip().lower()),
        ).fetchall()

    citations, values = [], set()
    for r in rows:
        for line in re.split(r"\r?\n", r["excerpt"]):
            m = TERMS_LINE.fullmatch(line)
            if m and int(m[1]) > 0:
                values.add(int(m[1]))
                citations.append({"document_id": r["document_id"], "revision": r["revision"], "line": line})

    if not citations:
        return {"status": "insufficient_evidence", "net_days": None, "citations": []}
    if len(values) > 1:
        return {"status": "conflicting_evidence", "net_days": None, "citations": citations}
    return {"status": "answered", "net_days": values.pop(), "citations": citations}
