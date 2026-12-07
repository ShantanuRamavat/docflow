"""Fails if extraction field accuracy or line-item F1 drops more than 2 points below the baseline.

    python evals/extraction/gate_extraction.py --result R.json --baseline evals/baselines/extraction_gemini.json [--update-baseline]"""

import argparse
import json
import sys
from pathlib import Path

MAX_DROP = 0.02

ap = argparse.ArgumentParser()
ap.add_argument("--result", required=True)
ap.add_argument("--baseline", required=True)
ap.add_argument("--update-baseline", action="store_true")
a = ap.parse_args()
res = json.loads(Path(a.result).read_text())
if a.update_baseline or not Path(a.baseline).exists():
    Path(a.baseline).write_text(json.dumps({k: res[k] for k in ("model", "prompt_version", "ran_at", "summary")}, indent=1))
    print(f"baseline written: {a.baseline}")
    sys.exit(0)
base, s = json.loads(Path(a.baseline).read_text())["summary"], res["summary"]
fails = [f"{k} {s[k]:.2%} is {base[k] - s[k]:.2%} below baseline {base[k]:.2%}"
         for k in ("field_accuracy", "line_item_f1") if s.get(k) is not None and base.get(k) is not None
         and base[k] - s[k] > MAX_DROP + 1e-9]
print("| metric | baseline | this run |\n|---|---|---|")
for k in ("field_accuracy", "line_item_f1", "docs_fully_correct", "avg_cost_usd", "p50_latency_ms"):
    print(f"| {k} | {base.get(k)} | {s.get(k)} |")
if fails:
    print("\nEXTRACTION GATE FAILED:\n- " + "\n- ".join(fails))
    sys.exit(1)
print("\nExtraction gate passed.")
