"""Builds the labeled receipt sets for the extraction eval. Images stay in evals/data/ (git-ignored).

CORD-v2 (CC BY 4.0, Indonesian receipts: line items, subtotal, tax, total):
    curl -L -o evals/data/raw/cord-v2-test.parquet \
      https://huggingface.co/api/datasets/naver-clova-ix/cord-v2/parquet/default/test/0.parquet
    python evals/extraction/prepare_datasets.py cord --parquet evals/data/raw/cord-v2-test.parquet --n 40

SROIE (ICDAR 2019 task 3: vendor, date, total), from a folder with img/*.jpg and key/*.txt (JSON per file):
    python evals/extraction/prepare_datasets.py sroie --folder path/to/SROIE/test --n 30

Your own receipts (kept private): put images in evals/data/private/ and write
evals/data/private/labels.jsonl by hand in the same format (see README)."""

import argparse
import json
import random
import re
from datetime import datetime
from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent
DATA = EVALS / "data"


def idr(value) -> float | None:
    """CORD prices are rupiah written with '.' or ',' as thousands separators ("60.000")."""
    if value is None:
        return None
    if isinstance(value, list):
        value = value[0]
    s = str(value).strip()
    neg = s.startswith("-")
    digits = re.sub(r"\D", "", s)
    if not digits:
        return None
    return -float(digits) if neg else float(digits)


def cord(parquet: Path, n: int, seed: int) -> None:
    import pyarrow.parquet as pq

    rows = pq.read_table(parquet).to_pylist()
    idx = sorted(random.Random(seed).sample(range(len(rows)), min(n, len(rows))))
    img_dir = DATA / "cord" / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for i in idx:
        gt = json.loads(rows[i]["ground_truth"])["gt_parse"]
        menu = gt.get("menu") or []
        menu = [menu] if isinstance(menu, dict) else menu
        items = []
        for m in menu:
            price = idr(m.get("price"))
            nm = m.get("nm")
            if isinstance(nm, list):
                nm = " ".join(map(str, nm))
            if nm and price is not None:
                items.append({"description": str(nm), "amount": price})
        sub, tot = gt.get("sub_total") or {}, gt.get("total") or {}
        if isinstance(sub, list):
            sub = sub[0]
        if isinstance(tot, list):
            tot = tot[0]
        fields = {"subtotal": idr(sub.get("subtotal_price")), "tax": idr(sub.get("tax_price")),
                  "total": idr(tot.get("total_price")), "line_items": items}
        fields = {k: v for k, v in fields.items() if v not in (None, [])}
        name = f"cord-test-{i:03d}.png"
        (img_dir / name).write_bytes(rows[i]["image"]["bytes"])
        out.append({"id": f"cord-{i:03d}", "source": "cord", "image": f"cord/images/{name}", "mime": "image/png",
                    "fields": fields})
    path = EVALS / "extraction" / "labels_cord.jsonl"
    path.write_text("\n".join(json.dumps(o) for o in out) + "\n")
    print(f"wrote {len(out)} CORD labels to {path}")


def sroie(folder: Path, n: int, seed: int) -> None:
    keys = sorted((folder / "key").glob("*.txt"))
    keys = sorted(random.Random(seed).sample(keys, min(n, len(keys))))
    out = []
    for k in keys:
        lab = json.loads(k.read_text(encoding="utf-8", errors="ignore"))
        img = folder / "img" / (k.stem + ".jpg")
        if not img.exists():
            continue
        d = None
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%Y-%m-%d", "%d %b %Y"):
            try:
                d = datetime.strptime(lab.get("date", "").strip(), fmt).date().isoformat()
                break
            except ValueError:
                continue
        total = re.sub(r"[^\d.]", "", lab.get("total", ""))
        fields = {"vendor": lab.get("company"), "date": d, "total": float(total) if total else None}
        out.append({"id": f"sroie-{k.stem}", "source": "sroie", "image": str(img.resolve()), "mime": "image/jpeg",
                    "fields": {k2: v for k2, v in fields.items() if v}})
    path = EVALS / "extraction" / "labels_sroie.jsonl"
    path.write_text("\n".join(json.dumps(o) for o in out) + "\n")
    print(f"wrote {len(out)} SROIE labels to {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", choices=["cord", "sroie"])
    ap.add_argument("--parquet", type=Path)
    ap.add_argument("--folder", type=Path)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=13)
    a = ap.parse_args()
    cord(a.parquet, a.n, a.seed) if a.dataset == "cord" else sroie(a.folder, a.n, a.seed)
