"""Extraction eval: field-level accuracy, line-item F1 and documents fully correct.

    python evals/extraction/run_extraction.py --model gemini:gemini-3.5-flash-lite --labels evals/extraction/labels_cord.jsonl
    python evals/extraction/run_extraction.py --oracle ...   # scores the labels against themselves (metric sanity check)

Number matching allows 1% (and treats '60.000' read as 60.0 instead of 60000 as correct, since CORD uses '.'
as a thousands separator). Vendors match on normalized text similarity >= 0.8; dates must match exactly."""

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EVALS.parent / "backend"))

from app.config import get_settings  # noqa: E402
from app.extraction.extractor import extract_receipt  # noqa: E402
from app.llm.factory import build_client  # noqa: E402

SCALARS = ["vendor", "date", "subtotal", "tax", "total"]


def num_eq(p, g) -> bool:
    if p is None or g is None:
        return p is None and g is None
    p, g = float(p), float(g)
    return abs(p - g) <= max(0.011, 0.01 * abs(g)) or abs(p * 1000 - g) <= max(1.0, 0.01 * abs(g))


def norm(s) -> str:
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def text_sim(a, b) -> float:
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def field_ok(name: str, p, g) -> bool:
    if name == "vendor":
        return p is not None and text_sim(p, g) >= 0.8
    if name == "date":
        return p == g
    return num_eq(p, g)


def item_f1(pred: list[dict], gold: list[dict]) -> tuple[float, float, float]:
    used, matched = set(), 0
    for g in gold:
        best, best_j = 0.0, None
        for j, p in enumerate(pred):
            if j in used or not num_eq(p.get("amount"), g["amount"]):
                continue
            s = text_sim(p.get("description"), g["description"])
            if s > best:
                best, best_j = s, j
        if best_j is not None and best >= 0.5:
            used.add(best_j)
            matched += 1
    prec = matched / len(pred) if pred else (1.0 if not gold else 0.0)
    rec = matched / len(gold) if gold else 1.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return prec, rec, f1


def score(pred: dict | None, gold: dict) -> dict:
    pred = pred or {}
    fields = {k: field_ok(k, pred.get(k), gold[k]) for k in SCALARS if k in gold}
    out = {"fields": fields}
    if "line_items" in gold:
        out["item_precision"], out["item_recall"], out["item_f1"] = item_f1(pred.get("line_items") or [],
                                                                            gold["line_items"])
    out["fully_correct"] = all(fields.values()) and out.get("item_f1", 1.0) == 1.0
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--labels", nargs="+", default=[str(EVALS / "extraction" / "labels_cord.jsonl")])
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--oracle", action="store_true", help="use the labels as predictions (checks the metrics)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    docs = [json.loads(line) for f in a.labels for line in Path(f).read_text().splitlines() if line.strip()]
    docs = docs[: a.limit] if a.limit else docs
    settings = get_settings()
    prompt = a.prompt or settings.extraction_prompt_version
    model = "oracle" if a.oracle else (a.model or settings.extraction_model)
    client = None if a.oracle else build_client(model, settings)

    def run(doc):
        if a.oracle:
            return {"id": doc["id"], "source": doc["source"], "pred": doc["fields"], "error": None, "cost_usd": 0,
                    "latency_ms": 0, **score(doc["fields"], doc["fields"])}
        img = Path(doc["image"])
        img = img if img.is_absolute() else EVALS / "data" / img
        o = extract_receipt(client, img.read_bytes(), doc["mime"], prompt_version=prompt)
        pred = o.fields.model_dump() if o.fields else None
        return {"id": doc["id"], "source": doc["source"], "pred": pred, "error": o.error, "cost_usd": o.cost_usd,
                "latency_ms": o.latency_ms, **score(pred, doc["fields"])}

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        rows = list(pool.map(run, docs))

    per_field = {}
    for k in SCALARS:
        vals = [r["fields"][k] for r in rows if k in r["fields"]]
        if vals:
            per_field[k] = round(sum(vals) / len(vals), 4)
    all_fields = [v for r in rows for v in r["fields"].values()]
    f1s = [r["item_f1"] for r in rows if "item_f1" in r]
    summary = {"n": len(rows), "field_accuracy": round(sum(all_fields) / len(all_fields), 4) if all_fields else None,
               "per_field": per_field, "line_item_f1": round(statistics.mean(f1s), 4) if f1s else None,
               "docs_fully_correct": round(sum(r["fully_correct"] for r in rows) / len(rows), 4),
               "invalid_outputs": sum(1 for r in rows if r["pred"] is None),
               "avg_cost_usd": round(statistics.mean(r["cost_usd"] for r in rows), 6),
               "p50_latency_ms": int(statistics.median(r["latency_ms"] for r in rows))}
    res = {"model": model, "prompt_version": prompt, "ran_at": datetime.now().isoformat(timespec="seconds"),
           "wall_seconds": round(time.time() - t0, 1), "summary": summary, "rows": rows}
    out = Path(a.out) if a.out else EVALS / "results" / f"extraction__{model.replace(':', '_')}__{prompt}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(summary, indent=1))
    print(f"saved {out}")


if __name__ == "__main__":
    main()
