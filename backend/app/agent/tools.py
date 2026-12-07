"""The agent's tools. Every tool is plain code scoped to the request's org."""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.checks import Check, basic_checks, money
from app.extraction.schema import ReceiptExtraction
from app.llm.base import ToolSpec
from app.models import Budget, Extraction, PolicyRule, Request, User
from app.policy import evaluate_rules

SPENT_STATUSES = ("approved", "paid")
PENDING_STATUSES = ("processing", "ready", "needs_review")
DUPLICATE_STATUSES = ("processing", "ready", "needs_review", "approved", "paid")


@dataclass
class ToolContext:
    db: Session
    request: Request
    extraction: ReceiptExtraction | None
    today: date
    called: list[str] = field(default_factory=list)

    @property
    def org_id(self) -> int:
        return self.request.org_id

    @property
    def submitted(self) -> date:
        return self.request.created_at.date() if self.request.created_at else self.today


def latest_extraction(db: Session, request_id: int) -> Extraction | None:
    return db.scalars(
        select(Extraction).where(Extraction.request_id == request_id, Extraction.valid.is_(True))
        .order_by(Extraction.id.desc()).limit(1)
    ).first()


def budget_categories(db: Session, org_id: int) -> list[str]:
    return list(db.scalars(select(Budget.category).where(Budget.org_id == org_id).order_by(Budget.category)))


def budget_status(db: Session, org_id: int, category: str, exclude_request_id: int | None = None) -> dict | None:
    b = db.scalars(select(Budget).where(Budget.org_id == org_id, func.lower(Budget.category) == category.lower())).first()
    if b is None:
        return None
    amt = func.coalesce(Request.approved_amount, Request.amount_claimed)
    spent = db.scalar(select(func.coalesce(func.sum(amt), 0)).where(
        Request.org_id == org_id, Request.category == b.category, Request.status.in_(SPENT_STATUSES))) or 0.0
    pq = select(func.coalesce(func.sum(Request.amount_claimed), 0)).where(
        Request.org_id == org_id, Request.category == b.category, Request.status.in_(PENDING_STATUSES))
    if exclude_request_id:
        pq = pq.where(Request.id != exclude_request_id)
    pending = db.scalar(pq) or 0.0
    return {"category": b.category, "allocated": round(b.allocated, 2), "spent": round(float(spent), 2),
            "pending_other_requests": round(float(pending), 2), "remaining": round(b.allocated - float(spent), 2)}


# ---- tools -------------------------------------------------------------------------------------

def get_budget(ctx: ToolContext, category: str) -> dict[str, Any]:
    st = budget_status(ctx.db, ctx.org_id, category, ctx.request.id)
    if st is None:
        return {"error": f"Unknown category '{category}'.", "valid_categories": budget_categories(ctx.db, ctx.org_id)}
    claim = ctx.request.amount_claimed
    st["this_claim"] = round(claim, 2)
    st["remaining_after_this_claim"] = round(st["remaining"] - claim, 2)
    st["fits_in_budget"] = claim <= st["remaining"] + 0.005
    return st


def policy_checks(ctx: ToolContext) -> list[Check]:
    if ctx.extraction is None:
        return []
    rules = [(r.rule_type, r.params_json) for r in ctx.db.scalars(
        select(PolicyRule).where(PolicyRule.org_id == ctx.org_id, PolicyRule.enabled.is_(True)).order_by(PolicyRule.id))]
    r = ctx.request
    return evaluate_rules(rules, ctx.extraction, r.amount_claimed, r.attendees, r.preapproval_ref, ctx.submitted)


def check_policy(ctx: ToolContext, request_id: int | None = None) -> dict[str, Any]:
    if request_id is not None and int(request_id) != ctx.request.id:
        return {"error": "You can only check the request under review.", "request_id": ctx.request.id}
    if ctx.extraction is None:
        return {"error": "No receipt data available."}
    checks = basic_checks(ctx.extraction, ctx.request.amount_claimed, ctx.today) + policy_checks(ctx)
    return {"checks": [c.model_dump() for c in checks],
            "failed": [c.id for c in checks if c.status == "fail"]}


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _vendor_match(a: str | None, b: str | None) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    return na == nb or (min(len(na), len(nb)) >= 4 and (na in nb or nb in na))


def find_duplicate_matches(ctx: ToolContext, vendor: str | None, date_: str | None, total: float | None,
                           receipt_number: str | None = None) -> list[dict[str, Any]]:
    rows = ctx.db.execute(
        select(Request, Extraction).join(Extraction, Extraction.request_id == Request.id)
        .where(Request.org_id == ctx.org_id, Request.id != ctx.request.id,
               Request.status.in_(DUPLICATE_STATUSES), Extraction.valid.is_(True))
        .order_by(Request.id.desc()).limit(2000)
    ).all()
    matches: dict[int, dict[str, Any]] = {}
    for req, ext in rows:
        f = ext.fields_json or {}
        reasons = []
        if ctx.request.file_sha256 and req.file_sha256 == ctx.request.file_sha256:
            reasons.append("identical file")
        same_vendor = _vendor_match(vendor, f.get("vendor"))
        if same_vendor and date_ and f.get("date") == date_ and total is not None and f.get("total") is not None \
                and abs(float(f["total"]) - float(total)) <= 0.01:
            reasons.append("same vendor, date and total")
        if same_vendor and receipt_number and _norm(f.get("receipt_number")) == _norm(receipt_number):
            reasons.append("same vendor and receipt number")
        if reasons and req.id not in matches:
            matches[req.id] = {"request_id": req.id, "member": req.member.name or req.member.email,
                               "vendor": f.get("vendor"), "date": f.get("date"), "total": f.get("total"),
                               "status": req.status, "submitted": req.created_at.date().isoformat(),
                               "match_reason": ", ".join(reasons)}
    return list(matches.values())


def find_duplicates(ctx: ToolContext, vendor: str | None = None, date: str | None = None,
                    total: float | None = None) -> dict[str, Any]:
    rn = ctx.extraction.receipt_number if ctx.extraction else None
    m = find_duplicate_matches(ctx, vendor, date, total, rn)
    return {"matches": m, "duplicate_found": bool(m)}


def get_member_history(ctx: ToolContext, member_id: int) -> dict[str, Any]:
    member = ctx.db.get(User, int(member_id))
    if member is None or member.org_id != ctx.org_id:
        return {"error": "Member not found in this organization."}
    reqs = list(ctx.db.scalars(select(Request).where(Request.member_id == member.id, Request.id != ctx.request.id)
                               .order_by(Request.id.desc())))
    by_status: dict[str, int] = {}
    for r in reqs:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    flags = []
    if by_status.get("rejected", 0) >= 2:
        flags.append(f"{by_status['rejected']} past requests rejected")
    return {"member_id": member.id, "name": member.name, "total_past_requests": len(reqs), "by_status": by_status,
            "recent": [{"request_id": r.id, "purpose": r.purpose[:120], "amount": r.amount_claimed,
                        "status": r.status, "submitted": r.created_at.date().isoformat()} for r in reqs[:8]],
            "flags": flags}


TOOL_FUNCS = {"get_budget": get_budget, "check_policy": check_policy,
              "find_duplicates": find_duplicates, "get_member_history": get_member_history}

TOOL_SPECS = [
    ToolSpec("get_budget", "Get allocated, spent and remaining money for one budget category, and whether this "
             "request's claim fits.",
             {"type": "object", "properties": {"category": {"type": "string"}}, "required": ["category"]}),
    ToolSpec("check_policy", "Run the receipt math checks and the org's spending rules in code against this "
             "request. Returns each check as pass/fail/skip with the reason and the action if failed.",
             {"type": "object", "properties": {"request_id": {"type": "integer"}}, "required": ["request_id"]}),
    ToolSpec("find_duplicates", "Find past requests in this org that match this receipt (same vendor, date and "
             "total, same receipt number, or identical file).",
             {"type": "object", "properties": {"vendor": {"type": "string"}, "date": {"type": "string"},
                                               "total": {"type": "number"}}, "required": ["vendor", "date", "total"]}),
    ToolSpec("get_member_history", "Get the submitting member's past requests, their outcomes and any flags.",
             {"type": "object", "properties": {"member_id": {"type": "integer"}}, "required": ["member_id"]}),
]


def run_tool(ctx: ToolContext, name: str, args: dict[str, Any]) -> dict[str, Any]:
    fn = TOOL_FUNCS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}."}
    try:
        result = fn(ctx, **args)
    except TypeError as exc:
        return {"error": f"Bad arguments for {name}: {exc}"}
    ctx.called.append(name)
    return result


# ---- hard checks for the guardrail and the inbox ----------------------------------------------

def hard_checks(ctx: ToolContext, category: str | None) -> list[Check]:
    """Every exact check, recomputed in code regardless of which tools the agent chose to call."""
    if ctx.extraction is None:
        return []
    ex = ctx.extraction
    checks = basic_checks(ex, ctx.request.amount_claimed, ctx.today) + policy_checks(ctx)

    dups = find_duplicate_matches(ctx, ex.vendor, ex.date, ex.total, ex.receipt_number)
    checks.append(Check(
        id="duplicate", name="Not a duplicate submission", source="duplicates", action_if_failed="reject",
        status="fail" if dups else "pass",
        detail=("Matches " + "; ".join(f"request #{d['request_id']} ({d['match_reason']}, {d['status']})"
                                        for d in dups) + ".") if dups else "No matching past request.",
    ))

    st = budget_status(ctx.db, ctx.org_id, category, ctx.request.id) if category else None
    if st is None:
        checks.append(Check(id="budget", name="Fits budget category", source="budget", status="fail",
                            detail=f"Category '{category}' is not one of the org's budget categories."))
    else:
        claim = ctx.request.amount_claimed
        ok = claim <= st["remaining"] + 0.005
        checks.append(Check(
            id="budget", name=f"Fits '{st['category']}' budget", source="budget", status="pass" if ok else "fail",
            detail=f"Claim {money(claim)}; {money(st['remaining'])} remaining of {money(st['allocated'])} "
                   f"({money(st['spent'])} spent).",
        ))
    return checks
