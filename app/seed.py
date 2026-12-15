"""Create demo credentials. Tokens are written to a 0600 file, never printed or committed."""
import argparse
import json
import os
import secrets

import psycopg

from .auth import hash_token

CREDENTIALS = {
    "alder_feed": ("alder", "feed"),
    "alder_ops": ("alder", "operations"),
    "alder_finance": ("alder", "finance"),
    "birch_feed": ("birch", "feed"),
    "birch_ops": ("birch", "operations"),
    "birch_finance": ("birch", "finance"),
}


def create_credentials(conn) -> dict:
    tokens = {}
    for name, (company, role) in CREDENTIALS.items():
        tokens[name] = secrets.token_urlsafe(32)
        conn.execute(
            """INSERT INTO credentials (name, token_hash, company, role) VALUES (%s, %s, %s, %s)
               ON CONFLICT (name) DO UPDATE SET token_hash = EXCLUDED.token_hash""",
            (name, hash_token(tokens[name]), company, role),
        )
    return tokens


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tokens.json")
    args = ap.parse_args()
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"]
    with psycopg.connect(url) as conn:
        tokens = create_credentials(conn)
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(tokens, f)
    print(f"wrote {len(tokens)} credentials to {args.out}")
