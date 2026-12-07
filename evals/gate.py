"""CI gate: fails the build when the decision eval regresses.

    python evals/gate.py --result evals/results/ci.json --baseline evals/baselines/decisions_heuristic.json
    python evals/gate.py ... --require-full-recall      # for LLM runs: every violation must be caught

Rules: hard-rule recall must be 100% (the code guardrail guarantees it); with --require-full-recall,
violation recall must also be 100%; decision accuracy may not drop more than 2 points below the baseline.
Pass --update-baseline to accept the new result as the baseline."""

import argparse
import json
import sys
from pathlib import Path

MAX_ACCURACY_DROP = 0.02


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--require-full-recall", action="store_true")
    ap.add_argument("--update-baseline", action="store_true")
    a = ap.parse_args()

    res = json.loads(Path(a.result).read_text())
    s = res["summary"]
    base_path = Path(a.baseline)
    if a.update_baseline:
        keep = {k: res[k] for k in ("label", "model", "mode", "prompt_version", "guardrail", "ran_at")}
        base_path.write_text(json.dumps({**keep, "summary": {k: v for k, v in s.items() if k != "by_tag"}}, indent=1))
        print(f"baseline updated: {base_path}")
        return 0
    base = json.loads(base_path.read_text())["summary"]

    failures = []
    if s["hard_rule_recall"] < 1.0:
        failures.append(f"hard-rule recall {s['hard_rule_recall']:.2%} < 100%")
    if a.require_full_recall and s["violation_recall"] < 1.0:
        failures.append(f"violation recall {s['violation_recall']:.2%} < 100%")
    drop = base["decision_accuracy"] - s["decision_accuracy"]
    if drop > MAX_ACCURACY_DROP + 1e-9:
        failures.append(f"decision accuracy {s['decision_accuracy']:.2%} dropped {drop:.2%} "
                        f"from baseline {base['decision_accuracy']:.2%} (limit {MAX_ACCURACY_DROP:.0%})")

    print("| metric | baseline | this run |\n|---|---|---|")
    for k in ["violation_recall", "hard_rule_recall", "decision_accuracy", "false_reject_rate", "avg_cost_usd",
              "p50_latency_ms"]:
        print(f"| {k} | {base.get(k)} | {s.get(k)} |")
    if failures:
        print("\nEVAL GATE FAILED:\n- " + "\n- ".join(failures))
        return 1
    print("\nEval gate passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
