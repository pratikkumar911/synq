"""Smoke check: /readyz reads the migrations table in Neon, then a real answer query runs."""
import argparse
import json
import sys

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://localhost:8000")
ap.add_argument("--tokens", default="tokens.json")
ap.add_argument("--reader", default="alder_finance")
ap.add_argument("--supplier", default="Kite Bearings")
args = ap.parse_args()

token = json.load(open(args.tokens))[args.reader]
with httpx.Client(base_url=args.url, timeout=30) as c:
    ready = c.get("/readyz")
    print("readyz", ready.status_code, ready.text)
    ans = c.post("/answers", json={"supplier": args.supplier, "question": "What are the payment terms?"},
                 headers={"Authorization": f"Bearer {token}"})
    print("answers", ans.status_code, ans.text)
    sys.exit(0 if ready.status_code == 200 and ans.status_code == 200 else 1)
