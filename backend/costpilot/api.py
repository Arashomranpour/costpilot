import os
import secrets
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from mangum import Mangum
from pydantic import BaseModel, Field

from . import world
from .store import Conflict, DynamoStore, MemoryStore


def make_store():
    name = os.getenv("SESSIONS_TABLE")
    if not name:
        return MemoryStore()
    import boto3
    return DynamoStore(boto3.resource("dynamodb").Table(name))


app = FastAPI(title="CostPilot")
store = make_store()


class Advance(BaseModel):
    n: int = Field(25, ge=1, le=200)


class Action(BaseModel):
    type: Literal["runaway", "apply", "drift"]
    feature: str | None = None


def change(sid: str, fn) -> dict:
    for _ in range(4):
        found = store.get(sid)
        if not found:
            raise HTTPException(404, "Session not found or expired.")
        version, state = found
        try:
            fn(state)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        try:
            store.put(sid, version, state)
            return world.view(state)
        except Conflict:
            continue
    raise HTTPException(503, "Busy, please retry.")


@app.post("/api/sessions", status_code=201)
def create():
    sid, state = secrets.token_urlsafe(18), world.new_world(secrets.randbits(32))
    store.put(sid, 0, state)
    return {"id": sid, "state": world.view(state)}


@app.get("/api/sessions/{sid}")
def read(sid: str):
    found = store.get(sid)
    if not found:
        raise HTTPException(404, "Session not found or expired.")
    return world.view(found[1])


@app.post("/api/sessions/{sid}/advance")
def advance(sid: str, body: Advance):
    return change(sid, lambda s: world.advance(s, body.n))


@app.post("/api/sessions/{sid}/actions")
def action(sid: str, body: Action):
    return change(sid, lambda s: world.act(s, body.type, body.feature))


handler = Mangum(app, lifespan="off")

# Local only: serve the built dashboard from the same port.
_site = Path(__file__).resolve().parents[2] / "frontend" / "out"
if _site.is_dir():
    app.mount("/", StaticFiles(directory=_site, html=True), name="site")
