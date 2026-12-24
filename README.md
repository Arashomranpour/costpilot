# CostPilot

**Cuts AI spend, and proves quality held before it switches anything.**

[Live demo](https://d1o4wtsts9u3x5.cloudfront.net) (no login) · [Design and limits](PLAN.md)

![CostPilot dashboard](assets/dashboard.jpg)

> The live demo uses **simulated** models, prices and traffic, so anyone can break it safely. The decision engine is
> real, and was also run against [real Bedrock models](#results-with-real-models).

## Try it in 60 seconds
1. **Start traffic.** Cheaper models answer copies of each request. Switch a feature once its model is proven safe.
2. **Release a runaway agent.** It is stopped when it repeats the same call with the same result.
3. **Secretly degrade** a switched model. Live audits notice and roll it back.

## Results with real models

The same engine, run on Amazon Bedrock on 2026-12-24 with AWS list prices:

| Task | Mistral Large 3 | Ministral 14B | Ministral 3B | Engine's choice | Cost cut |
|---|---|---|---|---|---|
| Invoice extraction | 100.0% | 100.0% (proven, 128 cases) | 68.8% (refused, 48 cases) | Ministral 14B | 77% |
| Refund policy | 97.9% | 60.4% (refused, 48 cases) | 43.8% (refused, 32 cases) | Mistral Large 3 | 0% |
| Ticket triage | 100.0% | 100.0% (proven, 128 cases) | 98.9% (proven, 352 cases) | Ministral 3B | 84% |

With equal traffic per task, the bill falls **57%**. The refund task stays on the large model because both cheaper
ones were clearly worse. The whole experiment cost $0.06.

**Read this with care.** Model answers, tokens and prices are real; the documents are synthetic, so that code can grade
every answer exactly. Real traffic will differ. An earlier pilot used an "add up this order" task; it was replaced before
the full run because the large model itself got only 12.5% right, which makes "no worse than large" meaningless.
The figure leaves out the one-off testing cost. Accuracy comes from tests that stop early, so treat it as approximate.
Reproduce with `uv run python -m experiments.real_models` in `backend` ([raw results](backend/experiments/results.json)).

## How it works

```mermaid
flowchart LR
  V[Visitor] --> CF[CloudFront]
  CF --> S3[S3: Next.js site]
  CF -->|/api| GW[API Gateway, rate limited]
  GW --> L[Lambda: FastAPI + engine]
  L --> D[(DynamoDB sessions, 24 h expiry)]
```

| Part | What it does |
|---|---|
| [`proof.py`](backend/costpilot/proof.py) | Paired sequential test (betting e-process). Valid at every look, so results can be watched live. Also the change detector behind rollbacks. |
| [`guard.py`](backend/costpilot/guard.py) | Stops loops, and reserves each call's worst-case cost before it runs, so a budget cannot be overshot. |
| [`ledger.py`](backend/costpilot/ledger.py) | Hash-chained decision log. |
| [`store.py`](backend/costpilot/store.py) | DynamoDB sessions with optimistic locking. |
| [`world.py`](backend/costpilot/world.py) | The simulated traffic for the demo. |

**The guarantee.** Across all first-round tests, the chance of approving a model that is more than 5 points worse is at
most 5%, if the grader is right and traffic stays similar. The tests check this by simulation with constant peeking.

## Run it locally

```powershell
cd frontend; npm ci; npm run build
cd ../backend; uv run uvicorn costpilot.api:app --port 8000
```

Open http://localhost:8000. Run the tests with `uv run pytest` in `backend`.

## Deploy to AWS

```powershell
cd backend; uv run python package.py
cd ../terraform/1_app; copy terraform.tfvars.example terraform.tfvars
terraform init; terraform plan -out=tfplan   # review first
terraform apply tfplan; terraform output -raw setup_instructions
```

No resource has a fixed hourly cost. `terraform destroy` removes everything.

## Author
Built by Alex Omra ([@Arashomranpour](https://github.com/Arashomranpour)).
