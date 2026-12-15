"""Apply versioned SQL migrations. Use the DIRECT (non-pooled) connection string."""
import os
import sys
from pathlib import Path

import psycopg

DIR = Path(__file__).resolve().parent.parent / "migrations"


def run(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(727274)")  # session lock: needs a direct connection
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        for f in sorted(DIR.glob("*.sql")):
            if f.name in done:
                continue
            with conn.transaction():
                conn.execute(f.read_text())
                conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (f.name,))
            print("applied", f.name)


if __name__ == "__main__":
    run(os.environ.get("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"])
    sys.exit(0)
