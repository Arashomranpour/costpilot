# CostPilot

**Cuts AI spend, and proves quality held before it switches anything.**

[Live demo](https://d1o4wtsts9u3x5.cloudfront.net) (free account needed) · [Design and limits](PLAN.md)

![CostPilot dashboard in simulation mode](assets/dashboard.jpg)

> The demo has two modes. **Simulation** uses simulated models, prices and traffic, so anyone can break it safely.
> **Live agent** runs a real agent on real models with your own Groq key. The decision engine is the same in both, and
> was also run against [real Bedrock models](#results-with-real-models).

## Try it in 60 seconds
0. **Create a free account** or sign in. Your run is saved for 7 days, on any device.
1. **Start traffic.** Cheaper models answer copies of each request. Switch a feature once its model is proven safe.
2. **Release a runaway agent.** It is stopped when it repeats the same call with the same result.
3. **Secretly degrade** a switched model. Live audits notice and roll it back.

## Live agent: real models, your own key

Open **Live agent** and paste a [Groq key](https://console.groq.com/keys) (a free one is enough).

![A real agent repeats the same failing order lookup four times and is stopped by the guard](assets/live-agent.png)

*A real run on GPT-OSS 120B: the order tool is broken on purpose, and the guard stops the agent after four identical calls.*

- **Run a ticket.** A refund agent looks up the order and the policy with tools, then decides. GPT-OSS 120B and 20B get
  the same ticket, and code checks both decisions. Every call, token, cost and response time on screen is real.
- **Break the order tool.** The lookup always fails and the agent is told to keep retrying. The guard stops it after four
  identical calls with the same result. If the agent gives up by itself, the page says so.
- **Unreadable replies.** Real models sometimes write a reply that Groq cannot parse. The agent retries, and the guard
  stops it if that keeps happening.

**Your key** stays in the page's memory until you refresh or press Forget key. It is sent with each request over HTTPS,
used to call Groq, and never saved or logged. Tests check storage, logs and error messages for it.

**Limits.** Tickets and orders are synthetic. Costs use Groq's list prices of 2026-12-24, and leave out replies Groq could
not parse because it reports no tokens for them. A free key allows about 100 requests per model a day, and proving a switch
usually takes over 100 tickets, so expect "Not proven" there.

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
  V -->|sign in| C[Clerk]
  CF --> S3[S3: Next.js site]
  CF -->|/api| GW[API Gateway, rate limited]
  GW --> L[Lambda: FastAPI + engine]
  L -->|public keys| C
  L -->|Live agent, visitor's key| G[Groq]
  L --> D[(DynamoDB: one run per user and mode, 7-day expiry)]
```

| Part | What it does |
|---|---|
| [`proof.py`](backend/costpilot/proof.py) | Paired sequential test (betting e-process). Valid at every look, so results can be watched live. Also the change detector behind rollbacks. |
| [`guard.py`](backend/costpilot/guard.py) | Stops loops, and reserves each call's worst-case cost before it runs, so a budget cannot be overshot. |
| [`ledger.py`](backend/costpilot/ledger.py) | Hash-chained decision log. |
| [`auth.py`](backend/costpilot/auth.py) | Checks the Clerk login on every API call: signature, expiry, issuer and origin. Refuses everyone if it is not configured. |
| [`store.py`](backend/costpilot/store.py) | One saved run per user and mode in DynamoDB, with optimistic locking. |
| [`live.py`](backend/costpilot/live.py) | The real agent: tools, synthetic tickets, grading and evidence. |
| [`groq.py`](backend/costpilot/groq.py) | One Groq call with the visitor's key. Never passes on Groq's own error text. |
| [`world.py`](backend/costpilot/world.py) | The simulated traffic for the demo. |

**The guarantee.** Across all first-round tests, the chance of approving a model that is more than 5 points worse is at
most 5%, if the grader is right and traffic stays similar. The tests check this by simulation with constant peeking.

## Sign-in

[Clerk](https://clerk.com) handles accounts. The site is static, so it has no Next.js middleware: the page hides the
dashboard until you sign in, and the API enforces it by verifying the Clerk token on every request. The user ID always
comes from that token, so one user cannot open another's run. CostPilot stores only the Clerk user ID and the demo
runs; names and emails stay in Clerk.

The demo uses a Clerk development instance, so the sign-in form shows a development label.

## Run it locally

Create a free Clerk application, then copy each `.env.example` and fill in your values:

| File | Value |
|---|---|
| `frontend/.env.local` | `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` (public) |
| `backend/.env` | `CLERK_ISSUER`, your Frontend API URL |

CostPilot does not need Clerk's secret key.

```powershell
cd frontend; npm ci; npm run build
cd ../backend; uv run --env-file .env uvicorn costpilot.api:app --port 8000
```

Open http://localhost:8000. Run the tests with `uv run pytest` in `backend`.

## Deploy to AWS

```powershell
cd backend; uv run python package.py
cd ../terraform/1_app; copy terraform.tfvars.example terraform.tfvars   # set clerk_issuer
terraform init; terraform plan -out=tfplan   # review first
terraform apply tfplan; terraform output -raw setup_instructions
```

No resource has a fixed hourly cost. `terraform destroy` removes everything.

## Author
Built by Alex Omra ([@Arashomranpour](https://github.com/Arashomranpour)).
