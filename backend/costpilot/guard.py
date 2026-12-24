"""Stops runaway agent runs before the next call is paid for."""

WINDOW = 6
REPEATS = 4


def new_run(budget: float) -> dict:
    return {"budget": budget, "spent": 0.0, "reserved": 0.0, "recent": [], "stopped": None}


def before_call(run: dict, worst_case_cost: float) -> str | None:
    """Reserve the worst-case cost. Returns the reason if the call must not happen."""
    if run["stopped"]:
        return run["stopped"]
    for item in run["recent"]:
        # Repeating a call is fine while results change (polling). Same call + same result is a loop.
        if run["recent"].count(item) >= REPEATS:
            run["stopped"] = "loop"
            return "loop"
    if run["spent"] + run["reserved"] + worst_case_cost > run["budget"]:
        run["stopped"] = "budget"
        return "budget"
    run["reserved"] += worst_case_cost
    return None


def after_call(run: dict, worst_case_cost: float, actual_cost: float, call: str, result: str) -> None:
    run["reserved"] = max(run["reserved"] - worst_case_cost, 0.0)
    run["spent"] += actual_cost
    run["recent"] = [*run["recent"], [call, result]][-WINDOW:]
