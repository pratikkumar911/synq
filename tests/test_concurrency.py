"""Real concurrent HTTP requests against a real Postgres pool (no mocks)."""
import asyncio
import random
from collections import Counter

import httpx

from app.main import app
from conftest import auth, db_one, ev


async def blast(token, bodies):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
        rs = await asyncio.gather(*[c.post("/events", json=b, headers=auth(token)) for b in bodies])
    return [(r.status_code, r.json().get("status") or r.json().get("error")) for r in rs]


def test_same_event_concurrently_applies_once(tokens):
    out = asyncio.run(blast(tokens["alder_feed"], [ev("e1")] * 15))
    print("same event x15:", Counter(out))
    assert Counter(out) == {(200, "applied"): 1, (200, "retry"): 14}
    assert db_one("SELECT count(*) FROM events")[0] == 1


def test_new_ids_same_revision(tokens):
    same = asyncio.run(blast(tokens["alder_feed"], [ev(f"s{i}") for i in range(15)]))
    print("same business fields:", Counter(same))
    assert Counter(same) == {(200, "applied"): 1, (200, "duplicate_revision"): 14}

    diff = asyncio.run(blast(tokens["alder_feed"], [ev(f"c{i}", doc="d2", excerpt=f"v{i}") for i in range(15)]))
    print("different business fields:", Counter(diff))
    assert Counter(diff) == {(200, "applied"): 1, (409, "revision_conflict"): 14}
    assert db_one("SELECT count(*) FROM events WHERE document_id = 'd2'")[0] == 1


def test_out_of_order_revisions_keep_highest(tokens):
    revs = list(range(1, 31))
    random.shuffle(revs)
    bodies = [ev(f"r{r}", rev=r, excerpt=f"Payment terms: net {r} days.") for r in revs]
    out = asyncio.run(blast(tokens["alder_feed"], bodies))
    print("30 shuffled revisions:", Counter(s for _, s in out))
    assert all(code == 200 for code, _ in out)
    assert db_one("SELECT revision, excerpt FROM documents") == (30, "Payment terms: net 30 days.")
    assert db_one("SELECT count(*) FROM events WHERE status = 'applied'")[0] >= 1
    assert db_one("SELECT count(*) FROM events")[0] == 30
