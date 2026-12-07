"""Decision eval: runs every scenario through the agent + guardrail and scores it.

    python evals/run_decisions.py --model heuristic
    python evals/run_decisions.py --model gemini:gemini-3.5-flash-lite
    python evals/run_decisions.py --model gemini:gemini-3.5-flash-lite --mode stuffed      # tools vs no tools
    python evals/run_decisions.py --model gemini:gemini-3.5-flash-lite --no-guardrail      # guardrail on vs off
    python evals/run_decisions.py --model gemini:gemini-3.5-flash-lite --prompt decision_v2
"""

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from harness import ROOT, SCENARIOS, load_scenario, validate_labels

from app.config import get_settings
from app.llm.factory import build_client
from app.pipeline import PipelineOptions, run_review

RESULTS = ROOT / "evals" / "results"


def run_one(sc: dict, client, opts_kw: dict) -> dict:
    db, req, ex, today = load_scenario(sc)
    try:
        run = run_review(db, req, ex, client, PipelineOptions(**opts_kw, today=today))
        db.commit()
        final = run.decision or "needs_review"  # agent failure -> treasurer, never an approval
        return {"id": sc["id"], "tag": sc["tag"], "expected": sc["expected_decision"], "final": final,
                "agent_decision": run.agent_decision, "guardrail_applied": run.guardrail_applied,
                "violation": sc["violation"], "hard_rule": sc["hard_rule"],
                "expected_category": sc["expected_category"], "category": run.category,
                "tool_calls": sum(1 for t in run.tool_calls_json if t["name"] != "submit_decision"),
                "cost_usd": run.cost_usd, "latency_ms": run.latency_ms, "error": run.error,
                "reasons": run.reasons_json, "reply": run.reply_draft}
    finally:
        db.close()


def summarize(rows: list[dict]) -> dict:
    def rate(xs):
        return round(sum(xs) / len(xs), 4) if xs else None

    viol = [r for r in rows if r["expected"] != "approve"]
    hard = [r for r in viol if r["hard_rule"]]
    clean = [r for r in rows if r["expected"] == "approve"]
    with_cat = [r for r in rows if r["expected_category"]]
    by_tag: dict[str, dict] = {}
    for r in rows:
        t = by_tag.setdefault(r["tag"], {"n": 0, "correct": 0, "approved": 0})
        t["n"] += 1
        t["correct"] += r["final"] == r["expected"]
        t["approved"] += r["final"] == "approve"
    return {
        "n": len(rows),
        "violation_recall": rate([r["final"] != "approve" for r in viol]),
        "hard_rule_recall": rate([r["final"] != "approve" for r in hard]),
        "decision_accuracy": rate([r["final"] == r["expected"] for r in rows]),
        "false_reject_rate": rate([r["final"] != "approve" for r in clean]),
        "category_accuracy": rate([r["category"] == r["expected_category"] for r in with_cat]),
        "agent_failure_rate": rate([r["final"] == "needs_review" for r in rows]),
        "wrong_approvals_blocked_by_guardrail": sum(1 for r in viol if r["guardrail_applied"]),
        "agent_wrong_approvals": sum(1 for r in viol if r["agent_decision"] == "approve"),
        "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in rows), 2),
        "avg_cost_usd": round(statistics.mean(r["cost_usd"] for r in rows), 6),
        "p50_latency_ms": int(statistics.median(r["latency_ms"] for r in rows)),
        "p95_latency_ms": int(sorted(r["latency_ms"] for r in rows)[int(0.95 * (len(rows) - 1))]),
        "by_tag": by_tag,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="heuristic", help="heuristic | gemini:<model> | openai:<model>")
    ap.add_argument("--mode", choices=["tools", "stuffed"], default="tools")
    ap.add_argument("--prompt", default=None, help="prompt version (default decision_v1, or decision_stuffed_v1)")
    ap.add_argument("--no-guardrail", action="store_true")
    ap.add_argument("--only", default=None, help="comma-separated tags to run")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--label", default=None)
    ap.add_argument("--out", default=None, help="write the result JSON here")
    args = ap.parse_args()

    scenarios = json.loads(SCENARIOS.read_text())
    problems = validate_labels(scenarios)
    if problems:
        raise SystemExit("Scenario labels disagree with the rules:\n" + "\n".join(problems))
    if args.only:
        scenarios = [s for s in scenarios if s["tag"] in args.only.split(",")]

    settings = get_settings()
    prompt = args.prompt or ("decision_stuffed_v1" if args.mode == "stuffed" else "decision_v1")
    client = build_client(args.model, settings)
    opts_kw = dict(extraction_model="provided", agent_model=args.model, extraction_prompt_version="provided",
                   agent_prompt_version=prompt, max_tool_calls=settings.agent_max_tool_calls,
                   deadline_s=settings.agent_deadline_s, mode=args.mode, guardrail=not args.no_guardrail)

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        rows = list(pool.map(lambda s: run_one(s, client, opts_kw), scenarios))
    summary = summarize(rows)
    label = args.label or f"{args.model.replace(':', '_')}__{args.mode}__{prompt}{'__noguard' if args.no_guardrail else ''}"
    result = {"label": label, "model": args.model, "mode": args.mode, "prompt_version": prompt,
              "guardrail": not args.no_guardrail, "ran_at": datetime.now().isoformat(timespec="seconds"),
              "wall_seconds": round(time.time() - t0, 1), "summary": summary, "rows": rows}
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) if args.out else RESULTS / f"decisions__{label}.json"
    out.write_text(json.dumps(result, indent=1, default=str))

    s = summary
    print(f"\n{label}  ({s['n']} scenarios, {result['wall_seconds']}s)")
    for k in ["violation_recall", "hard_rule_recall", "decision_accuracy", "false_reject_rate", "category_accuracy",
              "agent_failure_rate", "agent_wrong_approvals", "wrong_approvals_blocked_by_guardrail", "avg_tool_calls",
              "avg_cost_usd", "p50_latency_ms", "p95_latency_ms"]:
        print(f"  {k:40s} {s[k]}")
    print("  by tag:")
    for tag, t in sorted(s["by_tag"].items()):
        print(f"    {tag:22s} {t['correct']}/{t['n']} correct, {t['approved']} approved")
    wrong = [r for r in rows if r["final"] != r["expected"]]
    if wrong:
        print("  misses:")
        for r in wrong[:25]:
            print(f"    {r['id']:28s} expected {r['expected']:10s} got {r['final']:12s} {r['error'] or ''}")
    print(f"  saved {out}")


if __name__ == "__main__":
    main()
