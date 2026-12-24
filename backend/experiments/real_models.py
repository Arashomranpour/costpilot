"""Run CostPilot's proof on real Bedrock models.

Real: model answers, token counts, latency and the test itself. Synthetic: the documents, which are
generated so that every answer can be graded exactly by code (no LLM judge).
Usage: uv run python -m experiments.real_models [max_cases]
"""
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from costpilot import proof

REGION = "us-east-1"
URL = f"https://bedrock-mantle.{REGION}.api.aws/v1/chat/completions"
BASE = "mistral.mistral-large-3-675b-instruct"
CANDIDATES = ["mistral.ministral-3-3b-instruct", "mistral.ministral-3-14b-instruct"]  # cheapest first
PRICES = json.loads((Path(__file__).parent / "prices.json").read_text())  # USD per million tokens [in, out]
MARGIN, ALPHA, BATCH = 0.05, 0.05, 16
CREDENTIALS = boto3.Session().get_credentials()


def ask(model: str, prompt: str) -> tuple[str, float]:
    body = json.dumps({"model": model, "temperature": 0, "max_tokens": 200,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    for attempt in range(7):
        request = AWSRequest("POST", URL, data=body, headers={"Content-Type": "application/json"})
        SigV4Auth(CREDENTIALS, "bedrock-mantle", REGION).add_auth(request)
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, body, dict(request.headers)), timeout=45) as r:
                data = json.load(r)
            use, (p_in, p_out) = data["usage"], PRICES[model]
            cost = (use["prompt_tokens"] * p_in + use["completion_tokens"] * p_out) / 1e6
            return data["choices"][0]["message"]["content"] or "", cost
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503) or attempt == 6:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 6:
                raise
        time.sleep(2 ** attempt * 0.5 * (1 + random.random()))
    raise RuntimeError("unreachable")


def parse(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    try:
        value = json.loads(match.group()) if match else {}
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def extraction(rng):
    y, m, d = rng.choice([2025, 2026]), rng.randint(1, 12), rng.randint(1, 28)
    number, vat, total = f"F-{rng.randint(1000, 99999)}", f"B{rng.randint(10**7, 10**8 - 1)}", rng.randint(2000, 999999) / 100
    order, due = f"PO-{rng.randint(1000, 9999)}", rng.randint(1, 28)
    if rng.random() < 0.5:
        money = f"{total:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        doc = (f"FACTURA {number}\nPedido: {order}\nFecha de emisión: {d:02d}/{m:02d}/{y}\nVencimiento: {due:02d}/{m % 12 + 1:02d}/{y + (m == 12)}\n"
               f"CIF: {vat}\nBase imponible e IVA incluidos\nTOTAL A PAGAR: {money} EUR")
    else:
        doc = (f"INVOICE {number}   (your order {order})\nVAT no. {vat}\nIssued {d} {time.strftime('%B', (y, m, 1, 0, 0, 0, 0, 1, 0))} {y}, due in 30 days\n"
               f"Amount due: EUR {total:,.2f}")
    truth = {"invoice_number": number, "issue_date": f"{y}-{m:02d}-{d:02d}", "vat_id": vat, "total": total}
    prompt = ('Extract the fields from this invoice. Reply with JSON only: {"invoice_number": string, "issue_date": "YYYY-MM-DD", '
              f'"vat_id": string, "total": number}}\n\n{doc}')
    return prompt, lambda a: all(str(a.get(k)) == truth[k] for k in ("invoice_number", "issue_date", "vat_id")) and close(a.get("total"), total)


def close(value, truth) -> bool:
    return isinstance(value, (int, float)) and abs(value - truth) < 0.011


def refund(rng):
    days, price = rng.randint(1, 60), rng.randint(10, 600)
    opened, faulty, vip = rng.random() < 0.5, rng.random() < 0.4, rng.random() < 0.3
    limit = 45 if vip else 30
    answer = "escalate" if price > 400 else "approve" if faulty else "reject" if days > limit or opened else "approve"
    prompt = ("Apply the refund policy. Rules, in order; the first that matches decides:\n1. Price above 400 EUR: escalate.\n"
              "2. Faulty item: approve.\n3. Returned after more than 30 days (45 for VIP customers): reject.\n4. Opened item: reject.\n5. Otherwise: approve.\n\n"
              f"Case: {'VIP' if vip else 'regular'} customer, {price} EUR, returned after {days} days, {'opened' if opened else 'unopened'}, "
              f"{'faulty' if faulty else 'not faulty'}.\n" 'Reply with JSON only: {"decision": "approve" | "reject" | "escalate"}')
    return prompt, lambda a: a.get("decision") == answer


PROBLEMS = {
    "billing": ["I was charged twice this month", "my card was debited after I cancelled", "the invoice shows the wrong amount",
                "I still haven't received my refund", "the discount was not applied to my bill", "there is a fee I don't recognise"],
    "delivery": ["my parcel hasn't arrived", "the courier left the box at the wrong address", "tracking hasn't moved in a week",
                 "the package was sent to my old address", "the driver never showed up", "I need it to arrive before Friday"],
    "account": ["I can't log in", "the password reset email never comes", "I want to change my email address",
                "my profile is locked", "the verification code is always rejected", "please delete my user profile"],
    "product_fault": ["the screen flickers all the time", "it stopped turning on after two days", "the battery dies in an hour",
                      "one of the buttons is broken", "it makes a loud grinding noise", "it overheats when I use it"],
}


def triage(rng):
    now, before = rng.sample(list(PROBLEMS), 2)
    old = f"Last month I wrote because {rng.choice(PROBLEMS[before])}; that is solved now, thanks."
    new = f"{rng.choice(['Today', 'This time', 'Now', 'Since yesterday'])} the issue is different: {rng.choice(PROBLEMS[now])}."
    body = " ".join([old, new] if rng.random() < 0.5 else [new, old])
    prompt = ("Classify the customer's open problem. Reply with JSON only: "
              '{"category": "billing" | "delivery" | "account" | "product_fault"}\n\n'
              f"Order {rng.randint(10000, 99999)}. {body}")
    return prompt, lambda a: a.get("category") == now


TASKS = {"Invoice extraction": extraction, "Refund policy": refund, "Ticket triage": triage}


def run_task(name: str, limit: int) -> dict:
    alpha = proof.attempt_alpha(ALPHA, len(TASKS) * len(CANDIDATES), 1)
    tests = {m: {"pass": proof.new_test("not_worse", MARGIN, alpha), "fail": proof.new_test("worse", MARGIN, alpha),
                 "verdict": "undecided"} for m in CANDIDATES}
    stats = {m: {"n": 0, "correct": 0, "cost": 0.0} for m in [BASE, *CANDIDATES]}

    def one(job):
        model, prompt, grade = job
        text, cost = ask(model, prompt)
        return bool(grade(parse(text))), cost

    with ThreadPoolExecutor(BATCH) as pool:
        for start in range(0, limit, BATCH):
            active = [m for m in CANDIDATES if tests[m]["verdict"] == "undecided"]
            if not active:
                break
            cases = [TASKS[name](random.Random(f"{name}:{i}")) for i in range(start, min(start + BATCH, limit))]
            results = {m: list(pool.map(one, [(m, *c) for c in cases])) for m in [BASE, *active]}
            for m, rows in results.items():
                stats[m]["n"] += len(rows)
                stats[m]["correct"] += sum(ok for ok, _ in rows)
                stats[m]["cost"] += sum(c for _, c in rows)
            for m in active:
                for (cand, _), (base, _) in zip(results[m], results[BASE]):
                    t = tests[m]
                    if t["verdict"] == "undecided":
                        passed, failed = proof.update(t["pass"], cand, base), proof.update(t["fail"], cand, base)
                        t["verdict"] = "proven" if passed else "refused" if failed else "undecided"
    chosen = next((m for m in CANDIDATES if tests[m]["verdict"] == "proven"), BASE)
    models = {m: {"accuracy": round(s["correct"] / s["n"], 4), "cases": s["n"], "usd_per_1000": round(1000 * s["cost"] / s["n"], 5),
                  "verdict": tests[m]["verdict"] if m in tests else "baseline"} for m, s in stats.items()}
    return {"task": name, "chosen": chosen, "models": models, "experiment_usd": round(sum(s["cost"] for s in stats.values()), 4)}


if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 480
    started = time.time()
    with ThreadPoolExecutor(len(TASKS)) as pool:
        tasks = list(pool.map(lambda n: run_task(n, limit), TASKS))
    before = sum(t["models"][BASE]["usd_per_1000"] for t in tasks)
    after = sum(t["models"][t["chosen"]]["usd_per_1000"] for t in tasks)
    result = {"date": time.strftime("%Y-%m-%d"), "margin": MARGIN, "alpha": ALPHA, "max_cases": limit, "tasks": tasks,
              "bill_reduction_equal_traffic": round(1 - after / before, 4),
              "experiment_usd": round(sum(t["experiment_usd"] for t in tasks), 4), "seconds": round(time.time() - started)}
    print(json.dumps(result, indent=1))
    if limit >= 480:
        (Path(__file__).parent / "results.json").write_text(json.dumps(result, indent=1) + "\n")
