import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from costpilot import api, auth, groq, live
from costpilot.store import MemoryStore

ISSUER, ORIGIN = "https://clerk.test", "https://app.test"
KEY, OTHER = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
ROUTES = [("/api/session", {}), ("/api/session/advance", {"n": 1}), ("/api/session/actions", {"type": "runaway"}),
          ("/api/live", {}), ("/api/live/start", {}), ("/api/live/step", {}), ("/api/live/key", {})]


def token(key=KEY, alg="RS256", drop=(), **claims):
    now = int(time.time())
    body = {"sub": "user_1", "iss": ISSUER, "azp": ORIGIN, "nbf": now - 5, "exp": now + 60} | claims
    return jwt.encode({k: v for k, v in body.items() if k not in drop}, key, algorithm=alg)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CLERK_ISSUER", ISSUER)
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", ORIGIN)
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=KEY.public_key()))
    monkeypatch.setattr(auth, "key_client", lambda issuer: keys)
    monkeypatch.setattr(api, "store", MemoryStore())
    return TestClient(api.app)


def test_valid_token_is_accepted(client, monkeypatch):
    monkeypatch.setattr(groq, "models", lambda key: set(live.MODELS.values()))
    monkeypatch.setattr(live, "step", lambda s, key: None)
    for path, body in ROUTES:
        assert client.post(path, json=body, headers={"Authorization": f"Bearer {token()}"}).status_code == 200


@pytest.mark.parametrize("header", [
    "", "Bearer ", "Basic abc", "Bearer not-a-token",
    f"Bearer {token(key=OTHER)}",
    f"Bearer {token(exp=int(time.time()) - 60)}",
    f"Bearer {token(nbf=int(time.time()) + 600)}",
    f"Bearer {token(iss='https://evil.test')}",
    f"Bearer {token(azp='https://evil.test')}",
    f"Bearer {token(drop=['azp'])}",
    f"Bearer {token(drop=['exp'])}",
    f"Bearer {token(sts='pending')}",
    f"Bearer {token(key='x' * 40, alg='HS256')}",
    f"Bearer {token(key=None, alg='none')}",
], ids=["missing", "empty", "basic", "garbage", "wrong-key", "expired", "not-yet", "issuer", "origin", "no-origin",
        "no-expiry", "pending", "hs256", "alg-none"])
def test_bad_tokens_are_refused_on_every_route(client, header):
    for path, body in ROUTES:
        assert client.post(path, json=body, headers={"Authorization": header}).status_code == 401


def test_every_api_route_needs_sign_in(client):
    paths = {r.path for r in api.app.routes if r.path.startswith("/api")}
    assert paths == {p for p, _ in ROUTES}


def test_refuses_everyone_when_not_configured(client, monkeypatch):
    monkeypatch.delenv("CLERK_ISSUER")
    assert client.post("/api/session", json={}, headers={"Authorization": f"Bearer {token()}"}).status_code == 503


def test_key_server_outage_is_not_a_login_error(client, monkeypatch):
    def down(_):
        raise jwt.PyJWKClientConnectionError("down")
    monkeypatch.setattr(auth, "key_client", lambda issuer: SimpleNamespace(get_signing_key_from_jwt=down))
    assert client.post("/api/session", json={}, headers={"Authorization": f"Bearer {token()}"}).status_code == 503
