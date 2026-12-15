import hashlib
from dataclasses import dataclass

from fastapi import HTTPException, Request

from .db import get_pool


@dataclass
class Principal:
    name: str
    company: str
    role: str  # feed | operations | finance


def hash_token(token: str) -> str:
    # Tokens are 256-bit random values, so a plain SHA-256 is sufficient.
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate(request: Request) -> Principal:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "missing_credentials")
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT name, company, role FROM credentials WHERE token_hash = %s",
            (hash_token(token.strip()),),
        ).fetchone()
    if not row:
        raise HTTPException(401, "invalid_credentials")
    return Principal(**row)
