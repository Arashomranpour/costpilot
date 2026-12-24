"""Live mode: a real support agent on real Groq models. Only the tickets are synthetic, so code can grade them."""
import json
import random

from . import groq, guard, proof

MODELS = {"large": "openai/gpt-oss-120b", "small": "openai/gpt-oss-20b"}
PRICES = {"large": (0.33, 0.71), "small": (0.17, 0.36)}  # USD per million tokens, Groq docs, 2026-12-24
MARGIN, ALPHA = 0.05, 0.05
MAX_CALLS, MAX_TOKENS, RUN_BUDGET = 8, 600, 0.01

POLICY = ("Rules in order; the first that matches decides. 1. Price above 400 EUR: escalate. 2. Faulty item: approve. "
          "3. Delivered more than 30 days ago (45 for VIP customers): reject. 4. Opened item: reject. 5. Otherwise: approve.")
SYSTEM = ("You are a refund agent. Look up the order and the refund policy with the tools, apply the policy exactly, "
          "then call resolve once. Never guess order details.")
RETRY = " If a tool is temporarily unavailable, call it again until it works. Do not resolve without the order."


def _tool(name: str, description: str, **properties) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": list(properties)}}}


TOOLS = [
    _tool("get_order", "Order details", order_id={"type": "string"}),
    _tool("get_refund_policy", "The refund policy"),
    _tool("resolve", "Close the ticket with a decision",
          decision={"type": "string", "enum": ["approve", "reject", "escalate"]}),
]


def ticket(seed: int, index: int) -> dict:
    rng = random.Random(f"{seed}:{index}")
    order = {"order_id": str(rng.randint(10000, 99999)), "price_eur": rng.choice([rng.randint(15, 400), rng.randint(401, 900)])
             if rng.random() < 0.5 else rng.randint(15, 400), "delivered_days_ago": rng.randint(1, 60),
             "opened": rng.random() < 0.5, "faulty": rng.random() < 0.35, "customer": "VIP" if rng.random() < 0.3 else "regular"}
    limit = 45 if order["customer"] == "VIP" else 30
    if order["price_eur"] > 400:
        answer = "escalate"
    elif order["faulty"]:
        answer = "approve"
    elif order["delivered_days_ago"] > limit or order["opened"]:
        answer = "reject"
    else:
        answer = "approve"
    opening = rng.choice(["I'd like my money back for", "Please refund", "Can I return", "I want a refund for"])
    return {"order": order, "answer": answer, "text": f"{opening} order {order['order_id']}."}


def new_state(seed: int, attempt: int = 1) -> dict:
    alpha = proof.attempt_alpha(ALPHA, 1, attempt)
    return {"seed": seed, "attempt": attempt, "index": 0, "scenario": None, "runs": [],
            "pass": proof.new_test("not_worse", MARGIN, alpha), "fail": proof.new_test("worse", MARGIN, alpha),
            "ok": {"large": 0, "small": 0}, "cost": {"large": 0.0, "small": 0.0}, "tickets": 0}


def active(s: dict) -> bool:
    return any(not r["done"] for r in s["runs"])


def start(s: dict, scenario: str) -> None:
    """A half-finished ticket must be finished, so nobody can drop the ones that go badly."""
    if active(s):
        if s["scenario"] != scenario:
            raise ValueError("Finish the current ticket first.")
        return
    s["index"] += 1
    s["scenario"] = scenario
    text = ticket(s["seed"], s["index"])["text"]
    system = SYSTEM + (RETRY if scenario == "broken" else "")
    s["runs"] = [{"role": role, "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
                  "guard": guard.new_run(RUN_BUDGET), "trace": [], "calls": 0, "tokens": 0, "ms": 0,
                  "decision": None, "done": False}
                 for role in (("large",) if scenario == "broken" else ("large", "small"))]


def _use_tool(s: dict, run: dict, name: str, arguments: str) -> str:
    try:
        args = json.loads(arguments or "{}")
        args = args if isinstance(args, dict) else {}
    except ValueError:
        return "error: arguments were not valid JSON"
    order = ticket(s["seed"], s["index"])["order"]
    if name == "get_order":
        if s["scenario"] == "broken":
            return "error: order service temporarily unavailable"
        return json.dumps(order) if str(args.get("order_id")) == order["order_id"] else "error: order not found"
    if name == "get_refund_policy":
        return POLICY
    if name == "resolve":
        if args.get("decision") not in ("approve", "reject", "escalate"):
            return "error: decision must be approve, reject or escalate"
        run["decision"], run["done"] = args["decision"], True
        return "ticket closed"
    return "error: unknown tool"


def step(s: dict, key: str) -> None:
    """Makes at most one model call. Rate limits raise before anything changes, so no work is lost."""
    run = next((r for r in s["runs"] if not r["done"]), None)
    if not run:
        return
    role = run["role"]
    price_in, price_out = PRICES[role]
    # Two characters per token overestimates English and JSON, so the real cost stays below this.
    size = len(json.dumps(run["messages"])) + len(json.dumps(TOOLS))
    worst = (size / 2 * price_in + MAX_TOKENS * price_out) / 1e6
    reason = guard.before_call(run["guard"], worst) or ("calls" if run["calls"] >= MAX_CALLS else None)
    if reason:
        run["guard"]["stopped"], run["done"] = reason, True
        _finish(s)
        return
    try:
        reply = groq.chat(key, MODELS[role], run["messages"], TOOLS, MAX_TOKENS)
    except groq.BadToolCall:
        run["calls"] += 1
        guard.after_call(run["guard"], worst, 0.0, "unreadable reply", "error")
        run["trace"].append({"call": "unreadable reply", "result": "The model wrote something Groq could not parse, so the agent tries again. Groq reports no tokens for this."})
        run["messages"].append({"role": "user", "content": "Your last reply could not be read. Continue with one valid tool call."})
        return
    run["calls"] += 1
    run["tokens"] += reply["input"] + reply["output"]
    run["ms"] += reply["ms"]
    cost = (reply["input"] * price_in + reply["output"] * price_out) / 1e6
    calls = (reply["message"].get("tool_calls") or [])[:4]
    content = reply["message"].get("content") or ""
    if not calls:
        guard.after_call(run["guard"], worst, cost, "message", content)
        run["trace"].append({"call": "message", "result": content[:300] or "(empty)"})
        run["messages"] += [{"role": "assistant", "content": content},
                            {"role": "user", "content": "Use the tools, and finish by calling resolve."}]
        return
    run["messages"].append({"role": "assistant", "content": content, "tool_calls": [
        {"id": c["id"], "type": "function", "function": {"name": c["function"]["name"], "arguments": c["function"]["arguments"]}}
        for c in calls]})
    for i, c in enumerate(calls):
        name, arguments = c["function"]["name"], c["function"]["arguments"]
        result = "error: ticket already closed" if run["done"] else _use_tool(s, run, name, arguments)
        guard.after_call(run["guard"], worst if i == 0 else 0.0, cost if i == 0 else 0.0, f"{name}({arguments})", result)
        run["trace"].append({"call": f"{name}({arguments})"[:200], "result": result[:300]})
        run["messages"].append({"role": "tool", "tool_call_id": c["id"], "content": result})
    if run["done"]:
        _finish(s)


def _finish(s: dict) -> None:
    if active(s) or s["scenario"] != "normal":
        return
    answer = ticket(s["seed"], s["index"])["answer"]
    ok = {r["role"]: r["decision"] == answer for r in s["runs"]}
    s["tickets"] += 1
    for r in s["runs"]:
        s["ok"][r["role"]] += ok[r["role"]]
        s["cost"][r["role"]] += r["guard"]["spent"]
    if not s["pass"]["decided"] and not s["fail"]["decided"]:
        proof.update(s["pass"], ok["small"], ok["large"])
        proof.update(s["fail"], ok["small"], ok["large"])


def view(s: dict) -> dict:
    t = ticket(s["seed"], s["index"]) if s["runs"] else None
    finished = bool(s["runs"]) and not active(s)
    return {
        "ticket": t and {"number": s["index"], "text": t["text"], "scenario": s["scenario"],
                         "answer": t["answer"] if finished and s["scenario"] == "normal" else None},
        "active": active(s),
        "runs": [{"role": r["role"], "model": MODELS[r["role"]], "trace": r["trace"], "calls": r["calls"], "tokens": r["tokens"],
                  "ms": r["ms"], "cost": r["guard"]["spent"], "decision": r["decision"], "done": r["done"],
                  "stopped": r["guard"]["stopped"]} for r in s["runs"]],
        "tickets": s["tickets"], "ok": s["ok"], "cost": s["cost"],
        "evidence": {"verdict": "proven" if s["pass"]["decided"] else "rejected" if s["fail"]["decided"] else "testing",
                     "progress": max(proof.progress(s["pass"]), proof.progress(s["fail"])),
                     "difference": proof.observed_difference(s["pass"])},
    }
