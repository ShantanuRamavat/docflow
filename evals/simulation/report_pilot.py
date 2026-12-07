"""Turns evals/results/pilot.json into docs/simulation.md.

    python evals/simulation/report_pilot.py
"""

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def pct(n: float, d: float) -> str:
    return f"{100 * n / d:.1f}%" if d else "n/a"


def q(vals: list[float], p: float) -> float:
    v = sorted(vals)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))] if v else 0.0


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "evals" / "results" / "pilot.json"
    data = json.loads(src.read_text())
    rows = [r for r in data["rows"] if "request_id" in r]
    orgm = [r for r in data["rows"] if "org_metrics" in r]
    n = len(rows)
    viol = [r for r in rows if r["truth"] != "approve"]
    clean = [r for r in rows if r["truth"] == "approve"]
    caught = [r for r in viol if r["final"] not in ("approve",)]
    missed = [r for r in viol if r["final"] == "approve"]
    correct = [r for r in rows if r["final"] == r["truth"]]
    agent_ok = [r for r in rows if r["agent_decision"] == r["truth"]]
    false_reject = [r for r in clean if r["final"] == "reject"]
    false_hold = [r for r in clean if r["final"] == "needs_info"]
    no_rec = [r for r in rows if r["final"] is None]
    wrong_appr_agent = [r for r in viol if r["agent_decision"] == "approve"]
    saved = [r for r in wrong_appr_agent if r["guardrail_applied"]]
    approved_true = [r for r in clean if r["agent_category"]]
    cat_ok = [r for r in approved_true if r["agent_category"] == r["true_category"]]
    cost = [r["extraction_cost"] + r["agent_cost"] for r in rows]
    wall = [r["wall_s"] for r in rows]
    ex_valid = [r for r in rows if r["extraction_valid"]]
    fields = ["vendor", "date", "subtotal", "tax", "total", "n_items", "alcohol_flagged"]
    fully = [r for r in ex_valid if all(r["ex"][f] for f in fields)]
    by_kind: dict[str, list] = defaultdict(list)
    for r in rows:
        by_kind[r["kind"]].append(r)
    reasons = Counter(x for r in viol for x in r["truth_reasons"])

    L = []
    w = L.append
    w("# Simulated pilot\n")
    w("> **This is a simulation, not a user study.** The orgs, members, receipts and the treasurer are synthetic. "
      "Everything between the upload and the decision is the real system: the API, the real vision model reading "
      "each receipt photo, the code checks, the tool-calling agent and the guardrail. The numbers below measure "
      "the system's accuracy, cost and speed on a realistic request stream. They say nothing about how real "
      "treasurers behave (review time, how often they agree, how often they edit replies).\n")
    w(f"Run on {data['date']} with `{data['model']}` for both extraction and the agent; seed {data['seed']}; "
      f"{data['minutes']} minutes. Reproduce with `python evals/simulation/run_pilot.py` "
      "([run_pilot.py](../evals/simulation/run_pilot.py)).\n")
    w("## Set-up\n")
    w("- **3 synthetic orgs** with different budgets and rules (food caps of $12, $15 and $20 a head; alcohol "
      "banned everywhere, gift cards banned in one; receipt age limits of 45, 60 and 90 days; pre-approval above "
      "$150 or $250; one org caps any single request at $400).")
    w(f"- **{n} requests** from 6–9 members per org, submitted in order through `POST /requests`, so budgets run "
      "down and earlier approvals become duplicate targets, as in a real semester.")
    w("- **Receipts are rendered as phone photos**: real store formats (address, cashier, card line, auth code), "
      "abbreviated item names, mixed date formats, varied fonts, tilt, uneven light, blur, sensor noise and JPEG "
      "compression. About a quarter are low-resolution, shaky shots.")
    w(f"- **{len(viol)} of {n} ({pct(len(viol), n)}) break a rule or need a question**: "
      + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in reasons.most_common()) + ".")
    w("- **The treasurer is an oracle.** The simulator keeps its own ground truth (the true receipt, its own "
      "budget ledger and list of approved receipts) and applies the org's rules to it, independently of what "
      "the model read. The simulated treasurer then records that correct decision through the real decision "
      "endpoint.\n")

    w("## Results\n")
    w("| Metric | Result |\n|---|---|")
    w(f"| Requests that reached the treasurer with a recommendation | {pct(n - len(no_rec), n)} ({n - len(no_rec)}/{n}) |")
    w(f"| **Violations caught** (problem requests not recommended for approval) | **{pct(len(caught), len(viol))}** ({len(caught)}/{len(viol)}) |")
    w(f"| Final recommendation exactly right (approve / reject / needs info) | {pct(len(correct), n)} ({len(correct)}/{n}) |")
    w(f"| Agent's own recommendation right, before the guardrail | {pct(len(agent_ok), n)} |")
    w(f"| Clean requests wrongly rejected | {pct(len(false_reject), len(clean))} ({len(false_reject)}/{len(clean)}) |")
    w(f"| Clean requests sent back for info unnecessarily | {pct(len(false_hold), len(clean))} ({len(false_hold)}/{len(clean)}) |")
    w(f"| Wrong approvals by the agent / stopped by the guardrail | {len(wrong_appr_agent)} / {len(saved)} |")
    w(f"| Budget category right (clean requests) | {pct(len(cat_ok), len(approved_true))} |")
    w(f"| Receipts read into valid structured data | {pct(len(ex_valid), n)} |")
    w(f"| Receipts with every checked field right | {pct(len(fully), len(ex_valid))} |")
    for f in fields:
        label = {"n_items": "line-item count", "alcohol_flagged": "alcohol labelled correctly"}.get(f, f)
        w(f"| &nbsp;&nbsp;field: {label} | {pct(sum(r['ex'][f] for r in ex_valid), len(ex_valid))} |")
    w(f"| Cost per request (extraction + agent) | mean ${statistics.mean(cost):.4f}, total ${sum(cost):.2f} |")
    w(f"| Time from upload to recommendation | p50 {q(wall, .5):.1f} s, p95 {q(wall, .95):.1f} s |")
    w(f"| Tool calls per request (including the final submit_decision) | {statistics.mean(r['tool_calls'] for r in rows):.1f} (max {max(r['tool_calls'] for r in rows)}) |")
    w(f"\nAt this rate, a busy org's 500 requests a semester would cost about **${500 * statistics.mean(cost):.2f}** "
      "in model calls.\n")

    w("### By request type\n")
    w("| Type | Requests | Final right | Approved (should be 0 unless clean) |\n|---|---|---|---|")
    for k, rs in sorted(by_kind.items(), key=lambda kv: -len(kv[1])):
        w(f"| {k.replace('_', ' ')} | {len(rs)} | {sum(r['final'] == r['truth'] for r in rs)} | "
          f"{sum(r['final'] == 'approve' for r in rs)} |")

    wrong = [r for r in rows if r["final"] != r["truth"]]
    if wrong:
        w("\n### Every miss\n")
        w("| Org | Request | Type | Should be | Got | Why it should be | Failed checks the system saw |\n|---|---|---|---|---|---|---|")
        for r in wrong:
            w(f"| {r['org'].replace(' (sim)', '')} | #{r['request_id']} | {r['kind']} | {r['truth']} | {r['final']} | "
              f"{', '.join(r['truth_reasons']) or '–'} | {', '.join(r['failed_checks']) or '–'} |")
    w("\n**What the misses were.** Two clean receipts had their date misread by the vision model as "
      "2026-02-12 (a day/month mix-up), which made them look ten months old, so the age rule rejected them. One "
      "duplicate was flagged by the duplicate check but the agent chose *needs info* instead of *reject*; the "
      "guardrail only blocks approvals, so it stayed. All three would reach the treasurer, who sees the failed "
      "check and the receipt side by side.")
    if missed:
        w(f"\n**{len(missed)} problem request(s) were recommended for approval** (listed above). "
          "The treasurer still decides every request.")

    w("\n## Per-org numbers from the app's own metrics endpoint\n")
    w("These come from `GET /org/metrics`, the same endpoint a real pilot would read. Agreement is with the "
      "simulated (oracle) treasurer, so it measures how often the recommendation was right, not human trust.\n")
    for m in orgm:
        keep = {k: v for k, v in m.items() if k != "org_metrics" and not isinstance(v, (dict, list))}
        w(f"- **{m['org_metrics'].replace(' (sim)', '')}**: " + ", ".join(f"{k} = {v}" for k, v in keep.items()))

    w("\n## What this does and doesn't show\n")
    w("- **Shows:** how accurately the real pipeline reads realistic receipt photos and applies each org's rules, "
      "how many problem requests it catches, what it costs and how long it takes, under a request stream where "
      "budgets drain and duplicates appear over time.")
    w("- **Doesn't show:** real treasurer time saved, whether people trust or follow the recommendations, how "
      "often they rewrite the drafted reply, or how real (crumpled, handwritten, foreign-currency) receipts "
      "behave. The rendered receipts are cleaner than many real photos; the CORD extraction eval "
      "([RESULTS.md](../evals/RESULTS.md)) covers real scanned receipts. Those questions need the protocol in "
      "[impact.md](impact.md).")
    out = ROOT / "docs" / "simulation.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:60]))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
