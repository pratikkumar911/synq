import os

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
if not URL:
    pytest.exit("Set TEST_DATABASE_URL to a disposable Postgres (tests drop the public schema).")
os.environ["DATABASE_URL"] = URL

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import migrate, seed  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def tokens():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    migrate.run(URL)
    with psycopg.connect(URL) as conn:
        return seed.create_credentials(conn)


@pytest.fixture
def client(tokens):
    return TestClient(app)


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def ev(eid, doc="d1", rev=1, op="upsert", supplier="Kite Bearings", vis="operations",
       excerpt="Payment terms: net 30 days."):
    e = {"event_id": eid, "document_id": doc, "revision": rev, "operation": op}
    if op == "upsert":
        e.update(supplier=supplier, visibility=vis, excerpt=excerpt)
    return e


def ask(client, token, supplier="Kite Bearings", question="What are the payment terms?"):
    return client.post("/answers", json={"supplier": supplier, "question": question}, headers=auth(token))


def db_one(sql, params=()):
    with psycopg.connect(URL) as conn:
        return conn.execute(sql, params).fetchone()
