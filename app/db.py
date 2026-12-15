import os
import threading

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool = None
_lock = threading.Lock()


def get_pool() -> ConnectionPool:
    """App connections use DATABASE_URL (Neon *pooled* host).

    prepare_threshold=None disables server-side prepared statements, which
    PgBouncer transaction mode can't rely on.
    """
    global _pool
    with _lock:
        if _pool is None:
            _pool = ConnectionPool(
                os.environ["DATABASE_URL"],
                min_size=1,
                max_size=int(os.getenv("POOL_MAX", "10")),
                kwargs={"row_factory": dict_row, "prepare_threshold": None},
                open=True,
            )
    return _pool
