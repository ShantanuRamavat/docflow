"""Loads a decision scenario into a throwaway in-memory database and runs the real review pipeline on it."""

import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.agent.tools import ToolContext, hard_checks  # noqa: E402
from app.db import Base  # noqa: E402
from app.extraction.schema import ReceiptExtraction  # noqa: E402
from app.models import Budget, Extraction, Organization, PolicyRule, Request, User  # noqa: E402

SCENARIOS = ROOT / "evals" / "scenarios" / "scenarios.json"


def _ts(d: date) -> datetime:
    return datetime.combine(d, time(12, 0), tzinfo=UTC)


def load_scenario(sc: dict) -> tuple[Session, Request, ReceiptExtraction, date]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine, expire_on_commit=False)
    submitted = date.fromisoformat(sc["request"]["submitted"])

    org = Organization(name="Eval Org", invite_code="EVAL")
    db.add(org)
    db.flush()
    me = User(email="maya@umd.edu", name="Maya Patel", org_id=org.id)
    other = User(email="sam@umd.edu", name="Sam Okafor", org_id=org.id)
    db.add_all([me, other])
    db.flush()
    for b in sc["org"]["budgets"]:
        db.add(Budget(org_id=org.id, category=b["category"], allocated=b["allocated"]))
        if b.get("spent"):
            prior = Request(org_id=org.id, member_id=other.id, purpose="Earlier approved spending", amount_claimed=b["spent"],
                            approved_amount=b["spent"], category=b["category"], status="paid",
                            created_at=_ts(submitted - timedelta(days=30)))
            db.add(prior)
            db.flush()
            db.add(Extraction(request_id=prior.id, model="seed", prompt_version="seed", valid=True,
                              fields_json={"vendor": "Earlier vendor", "date": (submitted - timedelta(days=31)).isoformat(),
                                           "total": b["spent"], "line_items": []}))
    for rt, params in sc["org"]["rules"]:
        db.add(PolicyRule(org_id=org.id, rule_type=rt, params_json=params))
    for h in sc["history"]:
        hr = Request(org_id=org.id, member_id=me.id if h["member"] == "self" else other.id, purpose=h["purpose"],
                     amount_claimed=h["amount"], approved_amount=h["amount"] if h["status"] in ("approved", "paid") else None,
                     category=h["category"], status=h["status"], created_at=_ts(submitted - timedelta(days=h["days_ago"])))
        db.add(hr)
        db.flush()
        db.add(Extraction(request_id=hr.id, model="seed", prompt_version="seed", valid=True, fields_json=h["receipt"]))

    r = sc["request"]
    req = Request(org_id=org.id, member_id=me.id, purpose=r["purpose"], event=r["event"], amount_claimed=r["amount_claimed"],
                  attendees=r["attendees"], preapproval_ref=r["preapproval_ref"], status="processing",
                  created_at=_ts(submitted))
    db.add(req)
    db.flush()
    ex = ReceiptExtraction.model_validate(sc["receipt"])
    db.add(Extraction(request_id=req.id, model="provided", prompt_version="provided", valid=True,
                      fields_json=ex.model_dump()))
    db.commit()
    return db, req, ex, submitted


def validate_labels(scenarios: list[dict]) -> list[str]:
    """Each scenario must fail exactly the hard check it is labeled with (none for clean/judgment cases)."""
    problems = []
    for sc in scenarios:
        db, req, ex, today = load_scenario(sc)
        cat = sc["expected_category"] or sc["org"]["budgets"][0]["category"]
        failed = {c.id for c in hard_checks(ToolContext(db=db, request=req, extraction=ex, today=today), cat)
                  if c.status == "fail"}
        want = {sc["violation"]} if sc["hard_rule"] else set()
        if failed != want:
            problems.append(f"{sc['id']}: expected failures {want or '{}'}, code found {failed or '{}'}")
        db.close()
    return problems
