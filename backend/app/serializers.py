from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentRun, Decision, Extraction, Organization, Request, User


def user_out(u: User, org: Organization | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "org_id": u.org_id}
    if org is not None:
        out["org"] = {"id": org.id, "name": org.name}
        if u.role == "treasurer":
            out["org"]["invite_code"] = org.invite_code
    return out


def latest(db: Session, model: Any, request_id: int) -> Any:
    return db.scalars(select(model).where(model.request_id == request_id).order_by(model.id.desc()).limit(1)).first()


def extraction_out(e: Extraction | None) -> dict[str, Any] | None:
    if e is None:
        return None
    return {"id": e.id, "model": e.model, "prompt_version": e.prompt_version, "fields": e.fields_json,
            "valid": e.valid, "attempts": e.attempts, "error": e.error, "cost_usd": e.cost_usd,
            "latency_ms": e.latency_ms, "created_at": e.created_at}


def agent_run_out(r: AgentRun | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return {"id": r.id, "model": r.model, "prompt_version": r.prompt_version, "mode": r.mode,
            "agent_decision": r.agent_decision, "decision": r.decision, "guardrail_applied": r.guardrail_applied,
            "guardrail_note": r.guardrail_note, "category": r.category, "confidence": r.confidence,
            "reasons": r.reasons_json, "tool_calls": r.tool_calls_json, "checks": r.checks_json,
            "reply_draft": r.reply_draft, "error": r.error, "cost_usd": r.cost_usd, "latency_ms": r.latency_ms,
            "created_at": r.created_at}


def decision_out(d: Decision) -> dict[str, Any]:
    return {"id": d.id, "final_decision": d.final_decision, "agent_decision": d.agent_decision,
            "agreed_with_agent": d.agreed_with_agent, "category": d.category, "approved_amount": d.approved_amount,
            "reply_text": d.reply_text, "reply_edited": d.reply_edited, "note": d.note,
            "review_seconds": d.review_seconds, "decided_at": d.decided_at, "treasurer_id": d.treasurer_id}


def request_summary(db: Session, r: Request) -> dict[str, Any]:
    e = latest(db, Extraction, r.id)
    run = latest(db, AgentRun, r.id)
    f = (e.fields_json if e and e.valid else None) or {}
    return {"id": r.id, "purpose": r.purpose, "event": r.event, "amount_claimed": r.amount_claimed,
            "attendees": r.attendees, "status": r.status, "category": r.category, "created_at": r.created_at,
            "decided_at": r.decided_at, "member": {"id": r.member.id, "name": r.member.name, "email": r.member.email},
            "vendor": f.get("vendor"), "receipt_total": f.get("total"), "receipt_date": f.get("date"),
            "recommendation": run.decision if run else None,
            "guardrail_applied": run.guardrail_applied if run else False,
            "failed_checks": sum(1 for c in (run.checks_json if run else []) if c["status"] == "fail")}
