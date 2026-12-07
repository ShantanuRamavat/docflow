# Simulated pilot

> **This is a simulation, not a user study.** The orgs, members, receipts and the treasurer are synthetic. Everything between the upload and the decision is the real system: the API, the real vision model reading each receipt photo, the code checks, the tool-calling agent and the guardrail. The numbers below measure the system's accuracy, cost and speed on a realistic request stream. They say nothing about how real treasurers behave (review time, how often they agree, how often they edit replies).

Run on 2026-12-07 with `gemini:gemini-3.5-flash-lite` for both extraction and the agent; seed 2026; 16.7 minutes. Reproduce with `python evals/simulation/run_pilot.py` ([run_pilot.py](../evals/simulation/run_pilot.py)).

## Set-up

- **3 synthetic orgs** with different budgets and rules (food caps of $12, $15 and $20 a head; alcohol banned everywhere, gift cards banned in one; receipt age limits of 45, 60 and 90 days; pre-approval above $150 or $250; one org caps any single request at $400).
- **135 requests** from 6–9 members per org, submitted in order through `POST /requests`, so budgets run down and earlier approvals become duplicate targets, as in a real semester.
- **Receipts are rendered as phone photos**: real store formats (address, cashier, card line, auth code), abbreviated item names, mixed date formats, varied fonts, tilt, uneven light, blur, sensor noise and JPEG compression. About a quarter are low-resolution, shaky shots.
- **76 of 135 (56.3%) break a rule or need a question**: budget 44, food cap per attendee 14, claim within total 8, max receipt age days 8, banned item types 6, preapproval above 6, duplicate 5, purpose mismatch 4.
- **The treasurer is an oracle.** The simulator keeps its own ground truth (the true receipt, its own budget ledger and list of approved receipts) and applies the org's rules to it, independently of what the model read. The simulated treasurer then records that correct decision through the real decision endpoint.

## Results

| Metric | Result |
|---|---|
| Requests that reached the treasurer with a recommendation | 100.0% (135/135) |
| **Violations caught** (problem requests not recommended for approval) | **100.0%** (76/76) |
| Final recommendation exactly right (approve / reject / needs info) | 97.8% (132/135) |
| Agent's own recommendation right, before the guardrail | 97.8% |
| Clean requests wrongly rejected | 1.7% (1/59) |
| Clean requests sent back for info unnecessarily | 0.0% (0/59) |
| Wrong approvals by the agent / stopped by the guardrail | 0 / 0 |
| Budget category right (clean requests) | 100.0% |
| Receipts read into valid structured data | 100.0% |
| Receipts with every checked field right | 98.5% |
| &nbsp;&nbsp;field: vendor | 100.0% |
| &nbsp;&nbsp;field: date | 98.5% |
| &nbsp;&nbsp;field: subtotal | 100.0% |
| &nbsp;&nbsp;field: tax | 100.0% |
| &nbsp;&nbsp;field: total | 100.0% |
| &nbsp;&nbsp;field: line-item count | 100.0% |
| &nbsp;&nbsp;field: alcohol labelled correctly | 100.0% |
| Cost per request (extraction + agent) | mean $0.0033, total $0.45 |
| Time from upload to recommendation | p50 5.7 s, p95 7.3 s |
| Tool calls per request (including the final submit_decision) | 4.9 (max 7) |

At this rate, a busy org's 500 requests a semester would cost about **$1.66** in model calls.

### By request type

| Type | Requests | Final right | Approved (should be 0 unless clean) |
|---|---|---|---|
| clean | 76 | 74 | 50 |
| food cap | 14 | 14 | 0 |
| partial | 9 | 9 | 8 |
| over claim | 8 | 8 | 0 |
| old | 8 | 8 | 0 |
| alcohol | 6 | 6 | 0 |
| duplicate | 5 | 4 | 0 |
| preapproval | 5 | 5 | 0 |
| mismatch | 4 | 4 | 0 |

### Every miss

| Org | Request | Type | Should be | Got | Why it should be | Failed checks the system saw |
|---|---|---|---|---|---|---|
| Terrapin Robotics | #19 | clean | approve | reject | – | max_receipt_age_days |
| Cultural Student Association | #59 | clean | needs_info | reject | budget | max_receipt_age_days, budget |
| Debate Society | #102 | duplicate | reject | needs_info | duplicate, budget | duplicate, budget |

**What the misses were.** Two clean receipts had their date misread by the vision model as 2026-02-12 (a day/month mix-up), which made them look ten months old, so the age rule rejected them. One duplicate was flagged by the duplicate check but the agent chose *needs info* instead of *reject*; the guardrail only blocks approvals, so it stayed. All three would reach the treasurer, who sees the failed check and the receipt side by side.

## Per-org numbers from the app's own metrics endpoint

These come from `GET /org/metrics`, the same endpoint a real pilot would read. Agreement is with the simulated (oracle) treasurer, so it measures how often the recommendation was right, not human trust.

- **Terrapin Robotics**: requests_total = 45, decided = 45, agreement_rate = 0.978, reply_edit_rate = 0.0, median_review_seconds = None, median_hours_to_reply = 0.0, violations_flagged = 25, guardrail_interventions = 0, agent_failures = 0, avg_cost_usd = 0.00323, median_agent_latency_ms = 1610.0
- **Cultural Student Association**: requests_total = 45, decided = 45, agreement_rate = 0.978, reply_edit_rate = 0.0, median_review_seconds = None, median_hours_to_reply = 0.0, violations_flagged = 19, guardrail_interventions = 0, agent_failures = 0, avg_cost_usd = 0.00334, median_agent_latency_ms = 1571.0
- **Debate Society**: requests_total = 45, decided = 45, agreement_rate = 0.978, reply_edit_rate = 0.0, median_review_seconds = None, median_hours_to_reply = 0.0, violations_flagged = 29, guardrail_interventions = 0, agent_failures = 0, avg_cost_usd = 0.00338, median_agent_latency_ms = 1584.0

## What this does and doesn't show

- **Shows:** how accurately the real pipeline reads realistic receipt photos and applies each org's rules, how many problem requests it catches, what it costs and how long it takes, under a request stream where budgets drain and duplicates appear over time.
- **Doesn't show:** real treasurer time saved, whether people trust or follow the recommendations, how often they rewrite the drafted reply, or how real (crumpled, handwritten, foreign-currency) receipts behave. The rendered receipts are cleaner than many real photos; the CORD extraction eval ([RESULTS.md](../evals/RESULTS.md)) covers real scanned receipts. Those questions need the protocol in [impact.md](impact.md).
