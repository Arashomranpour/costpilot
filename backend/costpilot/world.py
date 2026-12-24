"""The demo world: simulated traffic going through the real decision engine.

State is a plain JSON document and randomness depends only on (seed, counter), so any
Lambda instance can continue any session. The engine never reads the true success rates.
"""
import random

from . import guard, ledger, proof

BASE = "large"
# Illustrative USD per million tokens (input, output). Not real vendor prices.
PRICES = {"large": (3.00, 15.00), "medium": (0.60, 2.40), "small": (0.10, 0.40)}
CANDIDATES = ["small", "medium"]  # cheapest first
# tokens in, tokens out, share of traffic, true success rates (hidden from the engine)
FEATURES = {
    "triage": ("Ticket triage", 900, 60, 0.40, {"large": 0.96, "medium": 0.96, "small": 0.955}),
    "invoice": ("Invoice extraction", 1800, 250, 0.25, {"large": 0.95, "medium": 0.95, "small": 0.80}),
    "summary": ("Report summaries", 4000, 500, 0.20, {"large": 0.93, "medium": 0.93, "small": 0.84}),
    "legal": ("Contract review", 6000, 700, 0.15, {"large": 0.92, "medium": 0.78, "small": 0.55}),
}
MARGIN, ALPHA = 0.05, 0.05
AUDIT_RATE, AUDIT_AVERAGE_RUN = 0.20, 10_000
DRIFTED_RATE = 0.60
RUN_BUDGET, RUNAWAY_CALLS, CALLS_PER_TICK = 1.00, 240, 5
MAX_REQUESTS, MAX_POINTS = 60_000, 300


def cost(model: str, tokens_in: float, tokens_out: float) -> float:
    a, b = PRICES[model]
    return (tokens_in * a + tokens_out * b) / 1e6


def _tests(attempt: int) -> dict:
    alpha = proof.attempt_alpha(ALPHA, len(FEATURES) * len(CANDIDATES), attempt)
    return {m: {"pass": proof.new_test("not_worse", MARGIN, alpha),
                "fail": proof.new_test("worse", MARGIN, alpha), "verdict": "testing"} for m in CANDIDATES}


def new_world(seed: int) -> dict:
    w = {"seed": seed, "requests": 0, "ticks": 0, "run": None, "ledger": [], "series": [],
         "spend": {"serving": 0.0, "testing": 0.0, "agents": 0.0},
         "without": {"serving": 0.0, "agents": 0.0},
         "correct": 0, "correct_without": 0,
         "features": {f: {"serving": BASE, "attempt": 1, "tests": _tests(1), "audit": None, "drift": False,
                          "requests": 0, "cost": 0.0, "cost_without": 0.0} for f in FEATURES}}
    ledger.append(w["ledger"], 0, "start", "Everything runs on the large model. Shadow tests started.")
    return w


def _offer(fs: dict) -> str | None:
    """Cheapest proven model, but only once every cheaper one has been ruled out."""
    if fs["serving"] != BASE:
        return None
    for m in CANDIDATES:
        verdict = fs["tests"][m]["verdict"]
        if verdict == "proven":
            return m
        if verdict == "testing":
            return None
    return None


def _request(w: dict) -> None:
    w["requests"] += 1
    rng = random.Random(f"{w['seed']}:{w['requests']}")
    name = rng.choices(list(FEATURES), [f[3] for f in FEATURES.values()])[0]
    label, t_in, t_out, _, rates = FEATURES[name]
    fs, size = w["features"][name], rng.uniform(0.6, 1.4)
    t_in, t_out = t_in * size, t_out * size
    difficulty = rng.random()

    def run(model: str) -> bool:
        rate = DRIFTED_RATE if fs["drift"] and model == fs["serving"] != BASE else rates[model]
        # Models mostly fail on the same hard requests, with some independent noise.
        return (difficulty if rng.random() < 0.8 else rng.random()) < rate

    base_ok, base_cost = run(BASE), cost(BASE, t_in, t_out)
    w["without"]["serving"] += base_cost
    w["correct_without"] += base_ok
    fs["requests"] += 1
    fs["cost_without"] += base_cost
    spent, testing, ok = base_cost, 0.0, base_ok

    if fs["serving"] == BASE:
        for m in CANDIDATES:
            t = fs["tests"][m]
            if t["verdict"] != "testing":
                continue
            testing += cost(m, t_in, t_out)
            cand_ok = run(m)
            passed = proof.update(t["pass"], cand_ok, base_ok)
            failed = proof.update(t["fail"], cand_ok, base_ok)
            if passed or failed:
                t["verdict"] = "proven" if passed else "rejected"
                diff = proof.observed_difference(t["pass"]) * 100
                what = "is safe" if passed else "is worse: switch refused"
                ledger.append(w["ledger"], w["requests"], t["verdict"],
                              f"{label}: {m} model {what} ({diff:+.1f} points over {t['pass']['n']} paired requests).")
    else:
        spent, ok = cost(fs["serving"], t_in, t_out), run(fs["serving"])
        if rng.random() < AUDIT_RATE:
            testing += base_cost
            if proof.watch(fs["audit"], ok, base_ok):
                diff = proof.observed_difference(fs["audit"]) * 100
                ledger.append(w["ledger"], w["requests"], "rollback",
                              f"{label}: quality fell {diff:+.1f} points over the last {fs['audit']['n']} audits. "
                              f"Rolled back from {fs['serving']} to large.")
                fs.update(serving=BASE, attempt=fs["attempt"] + 1, audit=None, drift=False)
                fs["tests"] = _tests(fs["attempt"])
    w["correct"] += ok
    w["spend"]["serving"] += spent
    w["spend"]["testing"] += testing
    fs["cost"] += spent + testing


def _agent_tick(w: dict) -> None:
    run = w["run"]
    if not run:
        return
    for _ in range(CALLS_PER_TICK):
        if run["step"] >= RUNAWAY_CALLS:
            return
        run["step"] += 1
        t_in = min(3000 + 700 * run["step"], 60_000)  # context grows on every step
        actual, worst = cost(BASE, t_in, 300), cost(BASE, t_in, 1000)
        w["without"]["agents"] += actual
        if run["guard"]["stopped"]:
            continue
        reason = guard.before_call(run["guard"], worst)
        if reason:
            why = "same call, same result" if reason == "loop" else "run budget reached"
            ledger.append(w["ledger"], w["requests"], "stopped",
                          f"Runaway agent stopped after {run['step'] - 1} calls: {why}.")
            continue
        # First two calls make progress, then the agent is stuck.
        result = f"page-{run['step']}" if run["step"] <= 2 else "timeout"
        guard.after_call(run["guard"], worst, actual, "search_orders(id=4417)", result)
        w["spend"]["agents"] += actual


def advance(w: dict, n: int) -> None:
    for _ in range(min(n, MAX_REQUESTS - w["requests"])):
        _request(w)
    _agent_tick(w)
    w["ticks"] += 1
    w["series"].append([w["requests"], round(sum(w["spend"].values()), 4), round(sum(w["without"].values()), 4)])
    if len(w["series"]) > MAX_POINTS:
        w["series"] = w["series"][::2]


def act(w: dict, kind: str, feature: str | None = None) -> None:
    if kind == "runaway":
        if w["run"] and w["run"]["step"] < RUNAWAY_CALLS:
            raise ValueError("An agent run is already in progress.")
        w["run"] = {"step": 0, "guard": guard.new_run(RUN_BUDGET)}
        ledger.append(w["ledger"], w["requests"], "agent", "Support agent started a run.")
        return
    if feature not in FEATURES:
        raise ValueError("Unknown feature.")
    fs, label = w["features"][feature], FEATURES[feature][0]
    if kind == "apply":
        model = _offer(fs)
        if not model:
            raise ValueError("No proven switch is available for this feature.")
        fs.update(serving=model, audit=proof.new_detector(MARGIN, AUDIT_AVERAGE_RUN))
        ledger.append(w["ledger"], w["requests"], "applied", f"{label}: switched to the {model} model. Audits on.")
    elif kind == "drift":
        if fs["serving"] == BASE:
            raise ValueError("Apply a switch before breaking it.")
        fs["drift"] = True
        ledger.append(w["ledger"], w["requests"], "drift", f"Demo: {label} {fs['serving']} model was secretly degraded.")
    else:
        raise ValueError("Unknown action.")


def view(w: dict) -> dict:
    spend, without = sum(w["spend"].values()), sum(w["without"].values())
    n = max(w["requests"], 1)
    features = []
    for f, (label, *_rest) in FEATURES.items():
        fs = w["features"][f]
        features.append({
            "id": f, "label": label, "serving": fs["serving"], "offer": _offer(fs), "drift": fs["drift"],
            "requests": fs["requests"], "cost": fs["cost"], "costWithout": fs["cost_without"],
            "audits": fs["audit"]["audits"] if fs["audit"] else 0,
            "tests": [{"model": m, "verdict": t["verdict"], "n": t["pass"]["n"],
                       "progress": max(proof.progress(t["pass"]), proof.progress(t["fail"])),
                       "difference": proof.observed_difference(t["pass"])} for m, t in fs["tests"].items()]})
    run = w["run"]
    return {"simulated": True, "requests": w["requests"], "done": w["requests"] >= MAX_REQUESTS,
            "spend": spend, "without": without,
            "agentSaving": w["without"]["agents"] - w["spend"]["agents"], "breakdown": w["spend"],
            "accuracy": w["correct"] / n, "accuracyWithout": w["correct_without"] / n,
            "margin": MARGIN, "features": features, "series": w["series"],
            "agent": run and {"stopped": run["guard"]["stopped"], "spent": run["guard"]["spent"],
                              "calls": run["step"], "running": run["step"] < RUNAWAY_CALLS},
            "ledger": w["ledger"][::-1][:40], "ledgerValid": ledger.verify(w["ledger"])}
