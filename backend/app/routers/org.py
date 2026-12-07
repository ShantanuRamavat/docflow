import csv
import io
import statistics
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tools import budget_status
from app.auth import require_org, require_treasurer
from app.db import get_db
from app.models import (
    AgentRun,
    AuditEvent,
    Budget,
    Decision,
    Extraction,
    Organization,
    PolicyRule,
    Request,
    User,
)
from app.policy import RULE_CATALOG, parse_rule
from app.routers.me import new_invite_code
from app.serializers import latest, user_out

router = APIRouter(tags=["org"])


@router.get("/org")
def get_org(user: User = Depends(require_org), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    return user_out(user, org)["org"]


@router.post("/org/invite-code")
def rotate_invite(user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    org.invite_code = new_invite_code()
    db.add(AuditEvent(org_id=org.id, actor_id=user.id, action="invite_rotated", entity="organization", entity_id=org.id))
    db.commit()
    return {"invite_code": org.invite_code}


@router.get("/org/members")
def members(user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.org_id == user.org_id).order_by(User.name)).all()
    return [user_out(u) for u in rows]


class RoleIn(BaseModel):
    role: Literal["member", "treasurer"]


@router.put("/org/members/{member_id}/role")
def set_role(member_id: int, body: RoleIn, user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    m = db.get(User, member_id)
    if m is None or m.org_id != user.org_id:
        raise HTTPException(404, "Member not found")
    if m.id == user.id and body.role != "treasurer":
        raise HTTPException(409, "You cannot remove your own treasurer role")
    m.role = body.role
    db.add(AuditEvent(org_id=user.org_id, actor_id=user.id, action="role_changed", entity="user", entity_id=m.id,
                      details_json={"role": body.role}))
    db.commit()
    return user_out(m)


# ---- budgets -----------------------------------------------------------------------------------

class BudgetIn(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    allocated: float = Field(ge=0, lt=10_000_000)


@router.get("/org/budgets")
def get_budgets(user: User = Depends(require_org), db: Session = Depends(get_db)):
    rows = db.scalars(select(Budget).where(Budget.org_id == user.org_id).order_by(Budget.category)).all()
    return [budget_status(db, user.org_id, b.category) for b in rows]


@router.put("/org/budgets")
def put_budgets(body: list[BudgetIn], user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    names = [b.category.strip() for b in body]
    if len({n.lower() for n in names}) != len(names):
        raise HTTPException(422, "Category names must be unique")
    existing = {b.category.lower(): b for b in db.scalars(select(Budget).where(Budget.org_id == user.org_id))}
    keep = set()
    for b in body:
        row = existing.get(b.category.strip().lower())
        if row:
            row.category, row.allocated = b.category.strip(), b.allocated
        else:
            db.add(Budget(org_id=user.org_id, category=b.category.strip(), allocated=b.allocated))
        keep.add(b.category.strip().lower())
    for k, row in existing.items():
        if k not in keep:
            db.delete(row)
    db.add(AuditEvent(org_id=user.org_id, actor_id=user.id, action="budgets_updated", entity="organization",
                      entity_id=user.org_id, details_json={"budgets": [b.model_dump() for b in body]}))
    db.commit()
    return get_budgets(user, db)


# ---- rules -------------------------------------------------------------------------------------

class RuleIn(BaseModel):
    rule_type: str
    params: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


def rule_out(r: PolicyRule) -> dict[str, Any]:
    return {"id": r.id, "rule_type": r.rule_type, "params": r.params_json, "enabled": r.enabled}


@router.get("/org/rule-types")
def rule_types():
    return RULE_CATALOG


@router.get("/org/rules")
def get_rules(user: User = Depends(require_org), db: Session = Depends(get_db)):
    return [rule_out(r) for r in db.scalars(select(PolicyRule).where(PolicyRule.org_id == user.org_id)
                                            .order_by(PolicyRule.id))]


@router.put("/org/rules")
def put_rules(body: list[RuleIn], user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    clean = []
    for r in body:
        try:
            parsed = parse_rule(r.rule_type, r.params)
        except ValidationError as exc:
            raise HTTPException(422, f"Invalid {r.rule_type}: {exc.errors(include_url=False)}") from exc
        params = parsed.model_dump(exclude={"rule_type"})
        if "types" in params:
            params["types"] = sorted({t.lower() for t in params["types"]})
        clean.append((r.rule_type, params, r.enabled))
    for old in db.scalars(select(PolicyRule).where(PolicyRule.org_id == user.org_id)):
        db.delete(old)
    db.add_all([PolicyRule(org_id=user.org_id, rule_type=t, params_json=p, enabled=e) for t, p, e in clean])
    db.add(AuditEvent(org_id=user.org_id, actor_id=user.id, action="rules_updated", entity="organization",
                      entity_id=user.org_id, details_json={"rules": [list(c) for c in clean]}))
    db.commit()
    return get_rules(user, db)


# ---- metrics and export ------------------------------------------------------------------------

def _median(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 2) if xs else None


@router.get("/org/metrics")
def metrics(user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    """Real-world numbers for the impact write-up, computed from the decisions table."""
    reqs = db.scalars(select(Request).where(Request.org_id == user.org_id)).all()
    ids = [r.id for r in reqs]
    by_status: dict[str, int] = {}
    for r in reqs:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    decisions = db.scalars(select(Decision).where(Decision.request_id.in_(ids)).order_by(Decision.id)).all() if ids else []
    first: dict[int, Decision] = {}
    for d in decisions:
        first.setdefault(d.request_id, d)
    with_agent = [d for d in first.values() if d.agreed_with_agent is not None]
    with_draft = [d for d in first.values() if d.agent_decision is not None]
    runs = [latest(db, AgentRun, i) for i in ids]
    runs = [r for r in runs if r is not None]
    exts = [latest(db, Extraction, i) for i in ids]
    created = {r.id: r.created_at for r in reqs}
    hours_to_reply = [(d.decided_at - created[d.request_id]).total_seconds() / 3600 for d in first.values()
                      if d.decided_at and created.get(d.request_id) and d.decided_at.tzinfo == created[d.request_id].tzinfo]
    cost = [(r.cost_usd or 0) + (e.cost_usd if e else 0) for r, e in zip(runs, exts, strict=False)]
    return {
        "requests_total": len(reqs), "by_status": by_status, "decided": len(first),
        "agreement_rate": round(sum(d.agreed_with_agent for d in with_agent) / len(with_agent), 3) if with_agent else None,
        "reply_edit_rate": round(sum(d.reply_edited for d in with_draft) / len(with_draft), 3) if with_draft else None,
        "median_review_seconds": _median([d.review_seconds for d in first.values() if d.review_seconds is not None]),
        "median_hours_to_reply": _median(hours_to_reply),
        "violations_flagged": sum(1 for r in runs if any(c["status"] == "fail" for c in r.checks_json)),
        "guardrail_interventions": sum(1 for r in runs if r.guardrail_applied),
        "agent_failures": sum(1 for r in runs if r.decision is None),
        "avg_cost_usd": round(sum(cost) / len(cost), 5) if cost else None,
        "median_agent_latency_ms": _median([float(r.latency_ms) for r in runs]),
    }


@router.get("/export.csv")
def export_csv(user: User = Depends(require_treasurer), db: Session = Depends(get_db)):
    rows = db.scalars(select(Request).where(Request.org_id == user.org_id, Request.status.in_(("approved", "paid")))
                      .order_by(Request.decided_at)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["request_id", "submitted", "decided", "member", "email", "purpose", "event", "category", "vendor",
                "receipt_date", "receipt_total", "amount_claimed", "approved_amount", "status"])
    for r in rows:
        e = latest(db, Extraction, r.id)
        f = (e.fields_json if e and e.valid else None) or {}
        w.writerow([r.id, r.created_at.date(), r.decided_at.date() if r.decided_at else "", r.member.name or "",
                     r.member.email, r.purpose, r.event or "", r.category or "", f.get("vendor") or "",
                     f.get("date") or "", f.get("total") or "", f"{r.amount_claimed:.2f}",
                     f"{(r.approved_amount or 0):.2f}", r.status])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="docflow-approved.csv"'})
