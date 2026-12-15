from conftest import ask, auth, ev


def feed(client, tokens, who, *events):
    for e in events:
        r = client.post("/events", json=e, headers=auth(tokens[who]))
        assert r.status_code == 200, r.text


def test_answered_insufficient_conflicting(client, tokens):
    feed(client, tokens, "alder_feed",
         ev("e1", doc="a", excerpt="Intro\nPayment terms: net 30 days.\nfooter"),
         ev("e2", doc="b", excerpt="Payment terms: net 30 days."),
         ev("e3", doc="c", supplier="Nut Co", excerpt="Payment terms: net 0 days.\nPayment terms: Net 30 days."),
         ev("e4", doc="d", supplier="Two Co", excerpt="Payment terms: net 30 days."),
         ev("e5", doc="e", supplier="Two Co", excerpt="Payment terms: net 45 days."))
    ops = tokens["alder_ops"]
    r = ask(client, ops, supplier="  kite BEARINGS ", question="  WHAT are the payment TERMS?  ").json()
    assert r["status"] == "answered" and r["net_days"] == 30
    assert r["citations"] == [
        {"document_id": "a", "revision": 1, "line": "Payment terms: net 30 days."},
        {"document_id": "b", "revision": 1, "line": "Payment terms: net 30 days."},
    ]
    assert ask(client, ops, supplier="Nut Co").json()["status"] == "insufficient_evidence"
    c = ask(client, ops, supplier="Two Co").json()
    assert c["status"] == "conflicting_evidence" and c["net_days"] is None and len(c["citations"]) == 2
    assert ask(client, ops, question="Who are you?").status_code == 400


def test_newer_revision_only_replaces_own_document(client, tokens):
    feed(client, tokens, "alder_feed",
         ev("e1", doc="a", excerpt="Payment terms: net 30 days."),
         ev("e2", doc="b", excerpt="Payment terms: net 30 days."),
         ev("e3", doc="a", rev=2, excerpt="Payment terms: net 60 days."))
    r = ask(client, tokens["alder_ops"]).json()
    assert r["status"] == "conflicting_evidence"  # a@2 (60) vs b@1 (30)


def test_company_and_role_isolation(client, tokens):
    # Same supplier name and document id in both companies.
    feed(client, tokens, "alder_feed", ev("e1", doc="d1", vis="finance", excerpt="Payment terms: net 30 days."))
    feed(client, tokens, "birch_feed", ev("e1", doc="d1", excerpt="Payment terms: net 90 days."))

    assert ask(client, tokens["alder_finance"]).json()["net_days"] == 30
    assert ask(client, tokens["birch_finance"]).json()["net_days"] == 90
    assert ask(client, tokens["birch_ops"]).json()["net_days"] == 90

    absent = ask(client, tokens["alder_ops"], supplier="Nobody").json()
    restricted = ask(client, tokens["alder_ops"]).json()  # only evidence is finance-only
    assert restricted == absent == {"status": "insufficient_evidence", "net_days": None, "citations": []}


def test_no_fallback_to_older_or_withdrawn_revision(client, tokens):
    feed(client, tokens, "alder_feed",
         ev("e1", doc="a", rev=1, vis="operations"),
         ev("e2", doc="a", rev=2, vis="finance"))  # latest is now restricted
    assert ask(client, tokens["alder_ops"]).json()["status"] == "insufficient_evidence"
    assert ask(client, tokens["alder_finance"]).json()["status"] == "answered"

    feed(client, tokens, "alder_feed", ev("e3", doc="a", rev=3, op="withdraw"))
    assert ask(client, tokens["alder_finance"]).json()["status"] == "insufficient_evidence"
