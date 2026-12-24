"""Anytime-valid tests on paired outcomes, using betting e-processes.

d = candidate_ok - baseline_ok, in {-1, 0, 1}, rescaled to x = (d + 1) / 2 in [0, 1].
Under the null hypothesis the wealth is a non-negative supermartingale, so by Ville's
inequality it ever reaches 1/alpha with probability at most alpha. That is why the result
may be checked after every request and stopped at any time.
"""
import math

MAX_BET = 0.9  # fraction of the largest bet that keeps wealth positive
DETECTOR_MIN_BET = 0.5  # a detector must always bet something, or it restarts forever


def new_test(kind: str, margin: float, alpha: float) -> dict:
    """kind 'not_worse': null is "worse by at least margin". kind 'worse': the reverse null."""
    if kind not in ("not_worse", "worse"):
        raise ValueError(kind)
    return {"kind": kind, "margin": margin, "alpha": alpha,
            "n": 0, "mean": 0.0, "m2": 0.0, "log_wealth": 0.0, "decided": False}


def update(t: dict, candidate_ok: bool, baseline_ok: bool) -> bool:
    """Add one paired outcome. Returns True once the null is rejected."""
    if t["decided"]:
        return True
    x = (int(candidate_ok) - int(baseline_ok) + 1) / 2
    null_mean = (1 - t["margin"]) / 2
    if t["kind"] == "worse":
        x, null_mean = 1 - x, 1 - null_mean
    # The bet uses earlier observations only; otherwise the guarantee is lost.
    n = t["n"]
    mean = (0.5 + n * t["mean"]) / (n + 1)
    var = (0.25 + t["m2"]) / (n + 1)
    edge = mean - null_mean
    bet = min(max(edge / (var + edge * edge), t.get("min_bet", 0.0)), MAX_BET / null_mean)
    t["log_wealth"] += math.log1p(bet * (x - null_mean))
    t["n"] = n + 1
    delta = x - t["mean"]
    t["mean"] += delta / t["n"]
    t["m2"] += delta * (x - t["mean"])
    t["decided"] = t["log_wealth"] >= math.log(1 / t["alpha"])
    return t["decided"]


def new_detector(margin: float, average_run: int) -> dict:
    """Watches for quality dropping by more than margin at an unknown later moment.

    A 'worse' test that restarts whenever its wealth falls to 1, so past good results cannot
    hide a new problem. The price is a different guarantee: while quality holds, false alarms
    come on average no sooner than every `average_run` audits (instead of a fixed probability).
    """
    return new_test("worse", margin, 1 / average_run) | {"audits": 0, "min_bet": DETECTOR_MIN_BET}


def watch(t: dict, candidate_ok: bool, baseline_ok: bool) -> bool:
    if t["decided"]:
        return True
    t["audits"] += 1
    if update(t, candidate_ok, baseline_ok):
        return True
    if t["log_wealth"] <= 0:
        t.update(n=0, mean=0.0, m2=0.0, log_wealth=0.0)
    return False


def progress(t: dict) -> float:
    return 1.0 if t["decided"] else min(max(t["log_wealth"] / math.log(1 / t["alpha"]), 0.0), 0.99)


def observed_difference(t: dict) -> float:
    """Candidate success rate minus baseline success rate."""
    if not t["n"]:
        return 0.0
    d = 2 * t["mean"] - 1
    return d if t["kind"] == "not_worse" else -d


def attempt_alpha(total: float, comparisons: int, attempt: int) -> float:
    """Split the error budget over comparisons and repeated attempts; the sum stays <= total."""
    return total / comparisons / (attempt * (attempt + 1))
