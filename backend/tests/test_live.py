import io
import json
import urllib.error

import pytest
from fastapi.testclient import TestClient

from costpilot import api, groq, live
from costpilot.auth import current_user
from costpilot.store import MemoryStore

KEY = "gsk_" + "a" * 40


def reply(*calls, content="", tokens=(500, 50)):
    return {"message": {"content": content, "tool_calls": [
        {"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]},
        "input": tokens[0], "output": tokens[1], "ms": 100}


def scripted(s, wrong=()):
    """A stand-in model: looks things up, then answers correctly unless its role is in `wrong`."""
    def chat(key, model, messages, tools, max_tokens):
        t = live.ticket(s["seed"], s["index"])
        if not any(m["role"] == "tool" for m in messages):
            return reply(("get_order", {"order_id": t["order"]["order_id"]}), ("get_refund_policy", {}))
        role = next(r for r, m in live.MODELS.items() if m == model)
        other = "reject" if t["answer"] != "reject" else "approve"
        return reply(("resolve", {"decision": other if role in wrong else t["answer"]}))
    return chat


def finish(s):
    for _ in range(30):
        if not live.active(s):
            return
        live.step(s, KEY)
    raise AssertionError("never finished")


def test_ticket_runs_both_models_and_is_graded(monkeypatch):
    s = live.new_state(1)
    monkeypatch.setattr(groq, "chat", scripted(s, wrong=("small",)))
    live.start(s, "normal")
    assert live.view(s)["ticket"]["answer"] is None  # not shown while the agents work
    finish(s)
    v = live.view(s)
    assert (v["tickets"], v["ok"]) == (1, {"large": 1, "small": 0})
    assert v["cost"]["large"] == pytest.approx(2 * (500 * 0.33 + 50 * 0.71) / 1e6)
    assert v["evidence"]["verdict"] == "testing" and v["evidence"]["difference"] == -1


def test_policy_answers_are_varied():
    answers = [live.ticket(7, i)["answer"] for i in range(200)]
    assert all(answers.count(a) > 20 for a in ("approve", "reject", "escalate"))


def test_broken_tool_loop_is_stopped_and_not_counted(monkeypatch):
    s = live.new_state(1)
    calls = []
    monkeypatch.setattr(groq, "chat", lambda *a: calls.append(1) or reply(("get_order", {"order_id": "1"})))
    live.start(s, "broken")
    finish(s)
    v = live.view(s)
    assert v["runs"][0]["stopped"] == "loop" and len(calls) == 4
    assert v["tickets"] == 0


def test_agent_that_never_resolves_is_stopped(monkeypatch):
    s = live.new_state(1)
    n = iter(range(100))
    monkeypatch.setattr(groq, "chat", lambda *a: reply(content=f"thinking {next(n)}"))
    live.start(s, "normal")
    finish(s)
    assert {r["guard"]["stopped"] for r in s["runs"]} == {"calls"} and s["ok"] == {"large": 0, "small": 0}


def test_invalid_tool_calls_do_not_crash(monkeypatch):
    s = live.new_state(1)
    bad = {"message": {"content": None, "tool_calls": [{"id": "x", "function": {"name": "resolve", "arguments": "{oops"}}]},
           "input": 1, "output": 1, "ms": 1}
    monkeypatch.setattr(groq, "chat", lambda *a: bad)
    live.start(s, "normal")
    finish(s)
    assert all(r["decision"] is None for r in s["runs"])

    def refuse(*a):
        raise groq.BadToolCall
    monkeypatch.setattr(groq, "chat", refuse)
    live.start(s, "normal")
    finish(s)


def test_ticket_cannot_be_abandoned():
    s = live.new_state(1)
    live.start(s, "normal")
    live.start(s, "normal")
    assert s["index"] == 1
    with pytest.raises(ValueError):
        live.start(s, "broken")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "store", MemoryStore())
    monkeypatch.setitem(api.app.dependency_overrides, current_user, lambda: "user_a")
    return TestClient(api.app)


def http_error(code, body=b"{}", **headers):
    def fail(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "x", headers, io.BytesIO(body))
    return fail


def test_rate_limit_waits_without_losing_work(client, monkeypatch):
    client.post("/api/live", json={})
    client.post("/api/live/start", json={})
    before = api.store.items["user_a:live"]
    monkeypatch.setattr("urllib.request.urlopen", http_error(429, **{"retry-after": "7"}))
    r = client.post("/api/live/step", headers={"X-Groq-Key": KEY})
    assert r.status_code == 200 and r.json()["wait"] == 7
    assert api.store.items["user_a:live"] == before


def test_key_is_never_stored_or_echoed(client, monkeypatch, caplog, capsys):
    client.post("/api/live", json={})
    client.post("/api/live/start", json={})
    seen = []

    def answer(request, timeout):
        seen.append(request.get_header("Authorization"))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "hi"}}],
                                      "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode())
    monkeypatch.setattr("urllib.request.urlopen", answer)
    texts = [client.post("/api/live/step", headers={"X-Groq-Key": KEY}).text]
    secret = b'{"error":{"message":"org_secret123"}}'
    for code, expected in ((401, 424), (500, 502), (403, 502)):
        monkeypatch.setattr("urllib.request.urlopen", http_error(code, secret))
        for path in ("step", "key"):
            r = client.post(f"/api/live/{path}", headers={"X-Groq-Key": KEY})
            assert r.status_code == expected
            texts.append(r.text)
    out = capsys.readouterr()
    everything = "".join(texts) + str(api.store.items) + caplog.text + out.out + out.err
    assert seen == [f"Bearer {KEY}"]
    assert KEY not in everything and "org_secret" not in everything


@pytest.mark.parametrize("key", ["", "nope", "sk_" + "a" * 40, "gsk_short", KEY + " x"])
def test_malformed_keys_never_reach_the_network(client, monkeypatch, key):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("network used"))
    assert client.post("/api/live/key", headers={"X-Groq-Key": key}).status_code == 424


def test_reset_keeps_counting_attempts(client):
    client.post("/api/live", json={})
    client.post("/api/live", json={"fresh": True})
    assert json.loads(api.store.items["user_a:live"][1])["attempt"] == 2


@pytest.mark.parametrize("code", ["tool_use_failed", "output_parse_failed"])
def test_unreadable_model_reply_is_retried_not_fatal(client, monkeypatch, caplog, code):
    client.post("/api/live", json={})
    client.post("/api/live/start", json={})
    body = json.dumps({"error": {"message": "org_secret123", "code": code}}).encode()
    monkeypatch.setattr("urllib.request.urlopen", http_error(400, body))
    r = client.post("/api/live/step", headers={"X-Groq-Key": KEY})
    run = r.json()["runs"][0]
    assert r.status_code == 200 and run["calls"] == 1 and not run["done"]
    assert run["trace"][0]["call"] == "unreadable reply"
    assert code in caplog.text and "org_secret" not in caplog.text
    for _ in range(4):
        r = client.post("/api/live/step", headers={"X-Groq-Key": KEY})
    assert r.json()["runs"][0]["stopped"] == "loop"  # endless failures are still stopped
