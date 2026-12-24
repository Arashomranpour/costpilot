# CostPilot: design

Cuts AI spend and proves quality held before it switches anything.

## What makes it different
1. **Proof before savings.** Cheaper models shadow real requests. A switch is offered only when an
   anytime-valid sequential test shows the cheaper model is not worse by more than the margin (5 points).
   Results can be watched live without inflating the error rate, which ordinary A/B tests don't allow.
2. **It says no.** Where the cheap model is worse, the switch is refused and the evidence is shown.
3. **Net savings only.** Shadow and audit calls are charged against the saving.
4. **Runaway agents are stopped mid-run**, by no-progress detection and by a hard per-run budget that
   reserves the worst-case cost *before* each call.
5. **Automatic rollback.** A second sequential test audits live traffic after a switch.
6. **Tamper-evident decisions.** Every decision is hash-chained.

## Live demo
Simulated models, prices and traffic. No API key. Sign-in with Clerk is required.

| Method | Path | Purpose |
|---|---|---|
| POST | /api/session | Continue the saved run, or start again with `fresh` |
| POST | /api/session/advance | Process n requests |
| POST | /api/session/actions | runaway, apply, drift |

Every route verifies the Clerk session token and uses its user ID as the storage key.

State is one JSON document per user in DynamoDB (optimistic locking, 7-day expiry), so any Lambda
instance can continue any session.

## Next
- Real gateway on Amazon Bedrock (Lambda IAM role, so no API keys), with per-visitor and global daily caps.
- Measure a real saving on production-like traffic, with a grader checked against human labels.
- Require a minimum baseline accuracy: "no worse than a bad model" is not a useful proof.

## Known limits
- The proof is only as good as the grader that marks answers right or wrong.
- It covers the traffic seen during the test; the audit exists because traffic changes.
