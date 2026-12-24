import copy
import random

import pytest

from costpilot import guard, ledger, proof, world


def run_test(kind, margin, alpha, p_minus, p_plus, n, rng):
    t = proof.new_test(kind, margin, alpha)
    for _ in range(n):
        u = rng.random()
        cand, base = (False, True) if u < p_minus else (True, False) if u < p_minus + p_plus else (True, True)
        if proof.update(t, cand, base):
            return True
    return False


@pytest.mark.parametrize("kind", ["not_worse", "worse"])
def test_false_positive_rate_with_constant_peeking(kind):
    """Exactly at the margin, checking after every request must still err at most alpha."""
    rng = random.Random(1)
    errors = sum(run_test(kind, 0.05, 0.05, 0.08, 0.03, 1500, rng) for _ in range(800))
    assert errors / 800 <= 0.05 + 0.02  # simulation tolerance


def test_power():
    rng = random.Random(2)
    assert sum(run_test("not_worse", 0.05, 0.003, 0.01, 0.01, 1500, rng) for _ in range(100)) >= 95
    assert sum(run_test("worse", 0.05, 0.003, 0.25, 0.02, 1500, rng) for _ in range(100)) >= 95


def test_detector_is_fast_even_after_long_good_history():
    rng, delays = random.Random(3), []
    for _ in range(40):
        t = proof.new_detector(0.05, 10_000)
        for _ in range(2000):
            u = rng.random()
            assert not proof.watch(t, u > 0.01, u < 0.99)
        for i in range(1, 400):
            if proof.watch(t, rng.random() > 0.38, True):
                break
        delays.append(i)
    assert sum(delays) / 40 < 60 and max(delays) < 150


def test_detector_false_alarms_at_the_margin():
    """Average run of 10,000 audits: at most about 20% may alarm within 2,000."""
    rng, alarms = random.Random(4), 0
    for _ in range(150):
        t = proof.new_detector(0.05, 10_000)
        for _ in range(2000):
            u = rng.random()
            if proof.watch(t, u > 0.08, not 0.08 < u < 0.11):
                alarms += 1
                break
    assert alarms / 150 <= 0.20


def test_error_budget_never_exceeds_total():
    assert 8 * sum(proof.attempt_alpha(0.05, 8, k) for k in range(1, 5000)) <= 0.05


def call(run, name, result, worst=0.01):
    reason = guard.before_call(run, worst)
    if not reason:
        guard.after_call(run, worst, worst / 2, name, result)
    return reason


def test_loop_is_stopped_but_polling_is_not():
    run = guard.new_run(10)
    assert [call(run, "a", "same") for _ in range(5)] == [None] * 4 + ["loop"]
    run = guard.new_run(10)
    assert all(call(run, "poll", f"{i}%") is None for i in range(50))


def test_alternating_loop_ends_at_budget_and_never_overspends():
    run = guard.new_run(0.10)
    reasons = [call(run, "ab"[i % 2], "same") for i in range(100)]
    assert reasons[-1] == "budget" and run["spent"] <= 0.10


def test_reservations_block_concurrent_overspend():
    run = guard.new_run(0.10)
    assert guard.before_call(run, 0.06) is None
    assert guard.before_call(run, 0.06) == "budget"


def test_ledger_detects_tampering():
    log = []
    for i in range(3):
        ledger.append(log, i, "x", str(i))
    assert ledger.verify(log)
    edited = copy.deepcopy(log)
    edited[1]["text"] = "changed"
    assert not ledger.verify(edited)
    assert not ledger.verify(log[1:])


def test_full_story():
    w = world.new_world(7)
    for _ in range(300):
        world.advance(w, 25)
    f = w["features"]
    assert f["legal"]["tests"]["small"]["verdict"] == "rejected"
    assert f["legal"]["tests"]["medium"]["verdict"] == "rejected"
    with pytest.raises(ValueError):
        world.act(w, "apply", "legal")
    world.act(w, "apply", "triage")
    world.act(w, "apply", "invoice")
    world.act(w, "runaway")
    for _ in range(60):
        world.advance(w, 25)
    assert w["run"]["guard"]["stopped"] == "loop"
    assert w["spend"]["agents"] < w["without"]["agents"] / 20
    world.act(w, "drift", "triage")
    for _ in range(200):
        world.advance(w, 25)
        if f["triage"]["serving"] == "large":
            break
    assert f["triage"]["serving"] == "large" and f["triage"]["attempt"] == 2
    assert ledger.verify(w["ledger"])


def test_unsafe_switch_rate_across_worlds():
    """Models truly worse than the margin should almost never be approved."""
    bad = {("invoice", "small"), ("summary", "small"), ("legal", "small"), ("legal", "medium")}
    wrong = 0
    for seed in range(40):
        w = world.new_world(seed)
        for _ in range(100):
            world.advance(w, 50)
        wrong += any(w["features"][f]["tests"][m]["verdict"] == "proven" for f, m in bad)
    assert wrong / 40 <= 0.05 + 0.05
