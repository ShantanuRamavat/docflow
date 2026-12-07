# Measuring impact with real treasurers

The goal is 3–5 active UMD student organizations, with numbers you measured yourself kept apart from numbers
you estimated.

## 1. Find treasurers

Email 10–15 treasurers. Find them through TerpLink org listings or the student activities finance office.
Offer to set up their budget categories and spending rules for them in a 15-minute call. Template:

> Subject: Free tool to speed up reimbursements for <Org>
>
> Hi <name>, I'm a UMD student building DocFlow, a tool that reads members' receipts, checks them against your
> budget and spending rules (food caps, no alcohol, receipt age), flags duplicates and drafts the reply, so
> approving a reimbursement takes one click. You stay in control of every decision. I'd love to set it up for
> <Org> for free this semester, and it takes about 15 minutes. Would you be open to trying it?

## 2. Measure the "before" (do this before they use DocFlow)

Sit with the treasurer (or screen-share) while they handle **10 real requests** their usual way: open the
receipt, check the spreadsheet and the rules, reply to the member. Time each one with a stopwatch from opening
the request to sending the reply. Record:

| org | request | minutes | violation found? | notes |
|---|---|---|---|---|

Report the median, not the mean.

## 3. Measure the "after"

The app records this itself. **Budget & metrics** (`GET /org/metrics`) shows:

- `median_review_seconds`: time on the review screen, from opening the request to clicking a decision
- `agreement_rate`: share of first decisions that matched the agent's recommendation
- `reply_edit_rate`: how often the treasurer changed the drafted reply
- `median_hours_to_reply`: from submission to decision (the member's wait)
- `violations_flagged`, `guardrail_interventions`, `requests_total`, `avg_cost_usd`

Review time on the screen leaves out the time spent sending the reply in their usual channel. Either time
that step separately for the same 10 requests, or say clearly that it's excluded.

## 4. What to write down

| number | source | measured or estimated |
|---|---|---|
| active orgs, users, requests processed | `/org/metrics` per org | measured |
| minutes per request, before | stopwatch, 10 requests per org | measured |
| minutes per request, after | `median_review_seconds` (+ reply step) | measured |
| agreement rate, reply edit rate | `decisions` table | measured |
| violations caught in real use | `violations_flagged`, confirmed by the treasurer | measured |
| hours saved per semester | (before − after) × expected requests | **estimate**: label it |

## 5. Resume lines to fill

- Built and deployed an AI reimbursement agent used by **[N]** student organizations that reads receipts,
  checks them against each org's budget and spending rules through tool calls, and drafts a decision for the
  treasurer to approve
- Cut reimbursement processing time from **[X]** to **[Y]** minutes per request across **[N]** real requests,
  with treasurers agreeing with the agent **[Z]%** of the time
- Caught **[X]%** of policy violations at **[Y]%** decision accuracy on a 78-scenario test set by enforcing hard
  rules in code and comparing **[N]** models (numbers from `evals/RESULTS.md`)
- Kept accuracy from regressing by running the eval suite in GitHub Actions on every pull request, and held
  cost to **$[X]** per request with Langfuse tracing
