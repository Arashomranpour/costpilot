import json

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from costpilot import api, world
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


def test_flow(store, monkeypatch):
    monkeypatch.setattr(api, "store", store)
    c = TestClient(api.app)
    sid = c.post("/api/sessions").json()["id"]
    assert c.post(f"/api/sessions/{sid}/advance", json={"n": 50}).json()["requests"] == 50
    assert c.get(f"/api/sessions/{sid}").json()["requests"] == 50
    assert c.post(f"/api/sessions/{sid}/actions", json={"type": "apply", "feature": "legal"}).status_code == 409
    assert c.post(f"/api/sessions/{sid}/actions", json={"type": "runaway"}).status_code == 200
    assert c.post(f"/api/sessions/{sid}/advance", json={"n": 9999}).status_code == 422
    assert c.get("/api/sessions/nope").status_code == 404


def test_stale_write_is_rejected(store):
    store.put("a", 0, {"x": 1})
    version, state = store.get("a")
    store.put("a", version, state)
    with pytest.raises(Conflict):
        store.put("a", version, state)


def test_lambda_handler_and_state_size():
    event = {"version": "2.0", "routeKey": "$default", "rawPath": "/api/sessions", "rawQueryString": "",
             "headers": {}, "isBase64Encoded": False,
             "requestContext": {"http": {"method": "POST", "path": "/api/sessions", "sourceIp": "1.1.1.1",
                                         "protocol": "HTTP/1.1", "userAgent": "t"}, "stage": "$default"}}
    assert api.handler(event, None)["statusCode"] == 201
    w = world.new_world(1)
    for _ in range(700):
        world.advance(w, 25)
    assert len(json.dumps(w)) < 100_000  # DynamoDB items are limited to 400 KB
