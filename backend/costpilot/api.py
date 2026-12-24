import os
import secrets
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from mangum import Mangum
from pydantic import BaseModel, Field

from . import groq, live, world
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


class Ticket(BaseModel):
    scenario: Literal["normal", "broken"] = "normal"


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


# ---------- Live mode: real models, paid by the visitor's own Groq key ----------
GroqKey = Annotated[str, Header(alias="X-Groq-Key", max_length=300)]


def change_live(user: str, fn, create: bool = False) -> dict:
    """Not retried on conflict: a second try would spend the visitor's tokens twice."""
    sid = f"{user}:live"
    version, state = store.get(sid) or (0, None)
    if not state:
        if not create:
            raise HTTPException(404, "Live run expired. Press Reset to start again.")
        state = live.new_state(secrets.randbits(32))
    wait = None
    try:
        state = fn(state) or state
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    except groq.KeyRejected:
        raise HTTPException(424, "Groq rejected this key. Check it at console.groq.com/keys.") from None
    except groq.RateLimited as e:
        wait = e.wait
    except groq.Unavailable:
        raise HTTPException(502, "Groq did not answer. Please try again.") from None
    if wait is None:
        try:
            store.put(sid, version, state)
        except Conflict:
            raise HTTPException(409, "Live mode is running in another tab.") from None
    return live.view(state) | {"wait": wait}


@app.post("/api/live/key")
def check_key(user: User, x_groq_key: GroqKey = ""):
    try:
        missing = set(live.MODELS.values()) - groq.models(x_groq_key)
    except groq.KeyRejected:
        raise HTTPException(424, "Groq rejected this key. Check it at console.groq.com/keys.") from None
    except (groq.RateLimited, groq.Unavailable):
        raise HTTPException(502, "Could not reach Groq to check the key. Please try again.") from None
    if missing:
        raise HTTPException(424, f"This key cannot use {', '.join(sorted(missing))}.")
    return {"ok": True}


@app.post("/api/live")
def open_live(body: Open, user: User):
    # A reset counts as a new attempt, so trying again until it passes cannot beat the test.
    return change_live(user, lambda s: live.new_state(secrets.randbits(32), s["attempt"] + 1) if body.fresh else None, create=True)


@app.post("/api/live/start")
def start_ticket(body: Ticket, user: User):
    return change_live(user, lambda s: live.start(s, body.scenario))


@app.post("/api/live/step")
def step_ticket(user: User, x_groq_key: GroqKey = ""):
    return change_live(user, lambda s: live.step(s, x_groq_key))


handler = Mangum(app, lifespan="off")

# Local only: serve the built dashboard from the same port.
_site = Path(__file__).resolve().parents[2] / "frontend" / "out"
if _site.is_dir():
    app.mount("/", StaticFiles(directory=_site, html=True), name="site")
