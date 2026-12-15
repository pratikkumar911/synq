"""Replay events.jsonl in file order, one request per line. Continues past errors."""
import argparse
import json

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("--url", default="http://localhost:8000")
ap.add_argument("--tokens", default="tokens.json")
args = ap.parse_args()

tokens = json.load(open(args.tokens))
with httpx.Client(base_url=args.url, timeout=30) as client:
    for n, line in enumerate(open(args.file), 1):
        if not line.strip():
            continue
        rec = json.loads(line)
        r = client.post("/events", json=rec["event"], headers={"Authorization": f"Bearer {tokens[rec['feed']]}"})
        print(n, rec["feed"], rec["event"].get("event_id"), r.status_code, r.text)
