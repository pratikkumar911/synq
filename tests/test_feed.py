from conftest import ask, auth, db_one, ev


def post(client, token, body):
    return client.post("/events", json=body, headers=auth(token))


def test_withdraw_then_stale_update_then_restore(client, tokens):
    f = tokens["alder_feed"]
    got = [
        post(client, f, ev("e1", rev=1)),
        post(client, f, ev("e2", rev=3, op="withdraw")),
        post(client, f, ev("e3", rev=2, excerpt="Payment terms: net 99 days.")),  # delayed
    ]
    assert [(r.status_code, r.json()["status"]) for r in got] == [(200, "applied"), (200, "applied"), (200, "stale")]
    print("statuses:", [r.json()["status"] for r in got])
    assert ask(client, tokens["alder_finance"]).json()["status"] == "insufficient_evidence"
    assert db_one("SELECT revision, withdrawn FROM documents") == (3, True)

    assert post(client, f, ev("e4", rev=4, excerpt="Payment terms: net 45 days.")).json()["status"] == "applied"
    assert ask(client, tokens["alder_finance"]).json()["net_days"] == 45


def test_retries_and_conflicts(client, tokens):
    f = tokens["alder_feed"]
    e = ev("e1")
    assert post(client, f, e).json() == {"status": "applied"}
    reordered = dict(reversed(list(e.items())))
    assert post(client, f, reordered).json() == {"status": "retry"}  # key order irrelevant
    assert post(client, f, ev("e1", excerpt="changed")).status_code == 409  # same id, new contents

    dup = post(client, f, ev("e2"))  # new id, same business fields
    assert dup.json() == {"status": "duplicate_revision"}
    assert post(client, f, ev("e3", excerpt="Payment terms: net 60 days.")).status_code == 409

    # conflict is detected even when that revision is already stale
    post(client, f, ev("e4", rev=5))
    post(client, f, ev("e5", rev=2))  # stale
    assert post(client, f, ev("e6", rev=2, supplier="Other")).status_code == 409
    print("events recorded:", db_one("SELECT count(*) FROM events")[0])
    assert db_one("SELECT count(*) FROM events")[0] == 4  # e1, e2, e4, e5; 409s and retries not stored


def test_malformed_input_changes_nothing(client, tokens):
    f = tokens["alder_feed"]
    bad = [
        {**ev("x"), "company": "birch"},                 # unknown field
        {**ev("x"), "revision": 0},
        {**ev("x"), "revision": "1"},
        {**ev("x"), "visibility": "public"},
        {**ev("x", op="withdraw"), "supplier": "Kite Bearings"},
        {k: v for k, v in ev("x").items() if k != "excerpt"},
        {**ev("x"), "event_id": ""},
    ]
    for b in bad:
        assert post(client, f, b).status_code == 422, b
    assert client.post("/events", content="{nope", headers=auth(f)).status_code == 422
    assert db_one("SELECT count(*) FROM documents")[0] == 0
    assert db_one("SELECT count(*) FROM events")[0] == 0


def test_auth_and_roles(client, tokens):
    assert client.post("/events", json=ev("e1")).status_code == 401
    assert post(client, tokens["alder_ops"], ev("e1")).status_code == 403      # reader can't ingest
    assert post(client, tokens["alder_finance"], ev("e1")).status_code == 403
    assert ask(client, tokens["alder_feed"]).status_code == 403                # feed can't read
