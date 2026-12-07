"""Seed a demo org with realistic requests (rendered receipt images, extraction, agent run).

    python scripts/seed_demo.py --treasurer you@umd.edu --member friend@umd.edu

Uses the rules-only heuristic agent unless AGENT_MODEL is set to a real model with a key."""

import argparse
import hashlib
import io
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.extraction.schema import ReceiptExtraction  # noqa: E402
from app.models import Budget, Extraction, Organization, PolicyRule, Request, User  # noqa: E402
from app.pipeline import PipelineOptions, run_review  # noqa: E402
from app.processor import get_processor  # noqa: E402
from app.routers.me import DEFAULT_BUDGETS, DEFAULT_RULES, new_invite_code  # noqa: E402
from app.storage import get_storage, new_receipt_key  # noqa: E402

SCENARIOS = Path(__file__).resolve().parents[2] / "evals" / "scenarios" / "scenarios.json"
PICK = ["clean-food-0", "clean-supplies-0", "clean-travel-0", "clean-marketing-0", "clean-tip", "food-cap-3",
        "alcohol-2", "over-claim-2", "old-receipt-1", "purpose-mismatch-0", "no-preapproval-0", "clean-food-6"]


def render(rec: dict) -> bytes:
    lines = [rec["vendor"].upper(), "", f"Date: {rec['date']}", f"Receipt #{rec['receipt_number']}", "-" * 30]
    for li in rec["line_items"]:
        lines.append(f"{li['description'][:22]:22s} {li['amount']:7.2f}")
    lines += ["-" * 30, f"{'SUBTOTAL':22s} {rec['subtotal']:7.2f}", f"{'TAX':22s} {rec['tax']:7.2f}"]
    if rec.get("tip"):
        lines.append(f"{'TIP':22s} {rec['tip']:7.2f}")
    lines += [f"{'TOTAL':22s} {rec['total']:7.2f}", "", rec.get("payment_method") or "", "", "THANK YOU!"]
    try:
        font = ImageFont.truetype("consola.ttf", 20)
    except OSError:
        font = ImageFont.load_default(size=20)
    img = Image.new("RGB", (460, 60 + 28 * len(lines)), "#fbfaf5")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((24, 24 + 28 * i), line, fill="#222", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--treasurer", required=True)
    ap.add_argument("--member", default="member.demo@umd.edu")
    ap.add_argument("--org", default="Demo Robotics Club")
    a = ap.parse_args()
    Base.metadata.create_all(engine)
    storage, proc = get_storage(), get_processor()
    scen = {s["id"]: s for s in json.loads(SCENARIOS.read_text())}
    today = date.today()

    with SessionLocal() as db:
        if db.scalars(select(User).where(User.email.in_([a.treasurer.lower(), a.member.lower()]))).first():
            raise SystemExit("Those users already exist; use different emails or a fresh database.")
        org = Organization(name=a.org, invite_code=new_invite_code())
        db.add(org)
        db.flush()
        t = User(email=a.treasurer.lower(), name="Demo Treasurer", org_id=org.id, role="treasurer")
        m = User(email=a.member.lower(), name="Maya Patel", org_id=org.id, role="member")
        db.add_all([t, m])
        db.add_all([Budget(org_id=org.id, category=c, allocated=x) for c, x in DEFAULT_BUDGETS])
        db.add_all([PolicyRule(org_id=org.id, rule_type=rt, params_json=p) for rt, p in DEFAULT_RULES])
        db.commit()

        for i, sid in enumerate(PICK):
            sc = scen[sid]
            shift = (today - date.fromisoformat(sc["request"]["submitted"])).days - (len(PICK) - i) // 3
            rec = dict(sc["receipt"])
            rec["date"] = (date.fromisoformat(rec["date"]) + timedelta(days=shift)).isoformat()
            png = render(rec)
            key = new_receipt_key(org.id, "receipt.png")
            storage.put(key, png, "image/png")
            r = sc["request"]
            req = Request(org_id=org.id, member_id=m.id, purpose=r["purpose"], event=r["event"],
                          amount_claimed=r["amount_claimed"], attendees=r["attendees"], preapproval_ref=r["preapproval_ref"],
                          s3_key=key, file_name="receipt.png", file_mime="image/png",
                          file_sha256=hashlib.sha256(png).hexdigest(),
                          created_at=datetime.now(UTC) - timedelta(days=(len(PICK) - i) // 3, hours=i))
            db.add(req)
            db.flush()
            ex = ReceiptExtraction.model_validate(rec)
            db.add(Extraction(request_id=req.id, model="seed", prompt_version="seed", fields_json=ex.model_dump(),
                              valid=True))
            run_review(db, req, ex, proc.agent, PipelineOptions.from_settings(get_settings()))
            db.commit()
            print(f"#{req.id:3d} {sid:22s} -> {req.status:12s} {db.get(Request, req.id).category}")
        # a duplicate of the first request
        first = db.scalars(select(Request).where(Request.org_id == org.id).order_by(Request.id)).first()
        e = db.scalars(select(Extraction).where(Extraction.request_id == first.id)).first()
        dup = Request(org_id=org.id, member_id=m.id, purpose=first.purpose, event=first.event,
                      amount_claimed=first.amount_claimed, attendees=first.attendees, s3_key=first.s3_key,
                      file_name="receipt.png", file_mime="image/png", file_sha256=first.file_sha256)
        first.status, first.approved_amount, first.decided_at = "approved", first.amount_claimed, datetime.now(UTC)
        db.add(dup)
        db.flush()
        ex = ReceiptExtraction.model_validate(e.fields_json)
        db.add(Extraction(request_id=dup.id, model="seed", prompt_version="seed", fields_json=e.fields_json, valid=True))
        run_review(db, dup, ex, proc.agent, PipelineOptions.from_settings(get_settings()))
        db.commit()
        print(f"#{dup.id:3d} duplicate of #{first.id}   -> {dup.status}")
        print(f"\nOrg '{org.name}' invite code: {org.invite_code}")


if __name__ == "__main__":
    main()
