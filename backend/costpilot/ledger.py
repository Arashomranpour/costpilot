"""Hash-chained decision log: changing or removing an earlier entry breaks verification."""
import hashlib
import json


def _digest(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def append(log: list, at: int, kind: str, text: str) -> None:
    entry = {"i": len(log), "at": at, "kind": kind, "text": text,
             "prev": log[-1]["hash"] if log else "0" * 64}
    entry["hash"] = _digest(entry)
    log.append(entry)


def verify(log: list) -> bool:
    prev = "0" * 64
    for i, e in enumerate(log):
        if e["i"] != i or e["prev"] != prev or e["hash"] != _digest(e):
            return False
        prev = e["hash"]
    return True
