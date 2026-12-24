import os
import secrets
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from mangum import Mangum
from pydantic import BaseModel, Field

from . import world
from .auth import current_user
from .store import Conflict, DynamoStore, MemoryStore


def make_store():
    name = os.getenv("SESSIONS_TABLE")
    if not name:
        return MemoryStore()
    import boto3
    return DynamoStore(boto3.resource("dynamodb").Table(name))


app = FastAPI(title="CostPilot")
store = make_store()
User = Annotated[str, Depends(current_user)]


class Open(BaseModel):
    fresh: bool = False


class Advance(BaseModel):
    n: int = Field(25, ge=1, le=200)


class Action(BaseModel):
    type: Literal["runaway", "apply", "drift"]
    feature: str | None = None


def change(user: str, fn) -> dict:
    for _ in range(4):
        found = store.get(user)
        if not found:
            raise HTTPException(404, "Session expired. Press Reset to start again.")
        version, state = found
        try:
            fn(state)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        try:
            store.put(user, version, state)
            return world.view(state)
        except Conflict:
            continue
    raise HTTPException(503, "Busy, please retry.")


@app.post("/api/session")
def open_session(body: Open, user: User):
    """Each user has one saved run: continue it, or replace it when `fresh` is set."""
    for _ in range(4):
        version, state = store.get(user) or (0, None)
        if state and not body.fresh:
            return world.view(state)
        state = world.new_world(secrets.randbits(32))
        try:
            store.put(user, version, state)
            return world.view(state)
        except Conflict:
            continue
    raise HTTPException(503, "Busy, please retry.")


@app.post("/api/session/advance")
def advance(body: Advance, user: User):
    return change(user, lambda s: world.advance(s, body.n))


@app.post("/api/session/actions")
def action(body: Action, user: User):
    return change(user, lambda s: world.act(s, body.type, body.feature))


handler = Mangum(app, lifespan="off")

# Local only: serve the built dashboard from the same port.
_site = Path(__file__).resolve().parents[2] / "frontend" / "out"
if _site.is_dir():
    app.mount("/", StaticFiles(directory=_site, html=True), name="site")
