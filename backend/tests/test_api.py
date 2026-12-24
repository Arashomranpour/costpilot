import json

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from costpilot import api, world
from costpilot.auth import current_user
from costpilot.store import Conflict, DynamoStore, MemoryStore


@pytest.fixture(params=["memory", "dynamo"])
def store(request, monkeypatch):
    if request.param == "memory":
        yield MemoryStore()
        return
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(k, "testing")
    with mock_aws():
        yield DynamoStore(boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="s", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}]))


def as_user(monkeypatch, store, user="user_a"):
    monkeypatch.setattr(api, "store", store)
    monkeypatch.setitem(api.app.dependency_overrides, current_user, lambda: user)
    return TestClient(api.app)


def test_flow(store, monkeypatch):
    c = as_user(monkeypatch, store)
    assert c.post("/api/session/advance", json={"n": 1}).status_code == 404
    assert c.post("/api/session", json={}).json()["requests"] == 0
    assert c.post("/api/session/advance", json={"n": 50}).json()["requests"] == 50
    assert c.post("/api/session", json={}).json()["requests"] == 50  # continues the saved run
    assert c.post("/api/session/actions", json={"type": "apply", "feature": "legal"}).status_code == 409
    assert c.post("/api/session/actions", json={"type": "runaway"}).status_code == 200
    assert c.post("/api/session/advance", json={"n": 9999}).status_code == 422
    other = as_user(monkeypatch, store, "user_b")
    assert other.post("/api/session", json={}).json()["requests"] == 0  # never sees user_a's run
    c = as_user(monkeypatch, store)
    assert c.post("/api/session", json={"fresh": True}).json()["requests"] == 0


def test_expired_run_can_be_replaced(monkeypatch):
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(k, "testing")
    with mock_aws():
        s = DynamoStore(boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="s", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}]))
        monkeypatch.setattr("costpilot.store.TTL_SECONDS", -10)
        s.put("a", 0, {"x": 1})
        assert s.get("a") is None
        monkeypatch.setattr("costpilot.store.TTL_SECONDS", 100)
        s.put("a", 0, {"x": 2})
        assert s.get("a")[1] == {"x": 2}


def test_stale_write_is_rejected(store):
    store.put("a", 0, {"x": 1})
    version, state = store.get("a")
    store.put("a", version, state)
    with pytest.raises(Conflict):
        store.put("a", version, state)


def test_lambda_handler_and_state_size(monkeypatch):
    monkeypatch.setenv("CLERK_ISSUER", "https://clerk.test")
    event = {"version": "2.0", "routeKey": "$default", "rawPath": "/api/session", "rawQueryString": "",
             "headers": {"content-type": "application/json"}, "body": "{}", "isBase64Encoded": False,
             "requestContext": {"http": {"method": "POST", "path": "/api/session", "sourceIp": "1.1.1.1",
                                         "protocol": "HTTP/1.1", "userAgent": "t"}, "stage": "$default"}}
    assert api.handler(event, None)["statusCode"] == 401
    w = world.new_world(1)
    for _ in range(700):
        world.advance(w, 25)
    assert len(json.dumps(w)) < 100_000  # DynamoDB items are limited to 400 KB
