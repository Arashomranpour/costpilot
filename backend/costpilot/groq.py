"""One Groq chat call with the visitor's own key. The key is used for the call and never stored or logged."""
import json
import logging
import re
import time
import urllib.error
import urllib.request

log = logging.getLogger(__name__)
BASE = "https://api.groq.com/openai/v1"
KEY_FORMAT = re.compile(r"gsk_[A-Za-z0-9]{20,200}")


class KeyRejected(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, wait: float):
        self.wait = wait


class BadToolCall(Exception):
    """The model wrote a reply or tool call that Groq could not parse. This happens now and then with real models."""


class Unavailable(Exception):
    pass


def _request(key: str, path: str, body: dict | None = None) -> dict:
    if not KEY_FORMAT.fullmatch(key):
        raise KeyRejected
    request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body else None, {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "costpilot/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=7) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # Groq's own error text can contain the visitor's organization ID, so it is never passed on.
        if e.code == 401:
            raise KeyRejected from None
        if e.code == 429:
            try:
                wait = float(e.headers.get("retry-after") or 10)
            except ValueError:
                wait = 10.0
            raise RateLimited(max(wait, 1.0)) from None
        try:
            code = json.loads(e.read()).get("error", {}).get("code")
        except (ValueError, AttributeError):
            code = None
        # Only the status and a plain error code are logged, never Groq's message or the key.
        safe = code if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,40}", code) else "unknown"
        log.warning("Groq error: status=%s code=%s", e.code, safe)
        if e.code == 400 and code in ("tool_use_failed", "output_parse_failed"):
            raise BadToolCall from None
        raise Unavailable from None
    except (OSError, ValueError) as e:
        log.warning("Groq call failed: %s", type(e).__name__)
        raise Unavailable from None


def models(key: str) -> set[str]:
    """Lists models. This checks the key without spending tokens."""
    return {m["id"] for m in _request(key, "/models")["data"]}


def chat(key: str, model: str, messages: list, tools: list, max_tokens: int) -> dict:
    started = time.monotonic()
    data = _request(key, "/chat/completions", {
        "model": model, "messages": messages, "tools": tools, "tool_choice": "auto", "temperature": 0,
        "reasoning_effort": "low", "max_completion_tokens": max_tokens})
    use = data["usage"]
    return {"message": data["choices"][0]["message"], "input": use["prompt_tokens"], "output": use["completion_tokens"],
            "ms": round((time.monotonic() - started) * 1000)}
