import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from . import answers
from .auth import authenticate
from .db import get_pool
from .ingest import Conflict, ingest
from .models import AnswerIn, EventIn

app = FastAPI(title="Synq procurement pilot")


@app.exception_handler(psycopg.Error)
async def db_error(request: Request, exc: psycopg.Error):
    # The transaction was rolled back; the caller can retry the same request safely.
    return JSONResponse({"error": "database_unavailable"}, status_code=503)


async def _body(request: Request) -> object:
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(422, "invalid_json")


def _validate(model, body):
    try:
        return model.model_validate(body)
    except ValidationError as e:  # never echo input values back
        raise HTTPException(422, [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()])


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    with get_pool().connection() as conn:
        row = conn.execute("SELECT max(version) AS v FROM schema_migrations").fetchone()
    return {"status": "ready", "migration": row["v"]}


@app.post("/events")
async def post_event(request: Request):
    principal = await run_in_threadpool(authenticate, request)
    if principal.role != "feed":
        raise HTTPException(403, "feed_credential_required")
    event = _validate(EventIn, await _body(request)).model_dump(exclude_unset=True)
    try:
        status = await run_in_threadpool(ingest, principal.company, event)
    except Conflict as c:
        return JSONResponse({"error": c.code}, status_code=409)
    return {"status": status}


@app.post("/answers")
async def post_answer(request: Request):
    principal = await run_in_threadpool(authenticate, request)
    if principal.role not in ("operations", "finance"):
        raise HTTPException(403, "reader_credential_required")
    q = _validate(AnswerIn, await _body(request))
    if q.question.strip().lower() != answers.SUPPORTED_QUESTION:
        raise HTTPException(400, "unsupported_question")
    return await run_in_threadpool(answers.answer, principal.company, principal.role, q.supplier)
