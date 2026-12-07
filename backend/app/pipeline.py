"""Processing steps run for every request: extract -> basic checks -> agent -> guardrail -> treasurer queue."""

import logging
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.loop import AgentOutcome, Mode, run_agent
from app.agent.tools import ToolContext, hard_checks
from app.config import Settings
from app.extraction.extractor import extract_receipt
from app.extraction.schema import ReceiptExtraction
from app.guardrail import apply_guardrail
from app.llm.base import LLMClient
from app.models import AgentRun, AuditEvent, Budget, Extraction, Request
from app.storage import Storage
from app.tracing import NOOP_TRACER, Tracer

log = logging.getLogger(__name__)


@dataclass
class PipelineOptions:
    extraction_model: str
    agent_model: str
    extraction_prompt_version: str
    agent_prompt_version: str
    max_tool_calls: int = 6
    deadline_s: float = 120.0
    mode: Mode = "tools"
    guardrail: bool = True
    today: date | None = None
    tracer: Tracer = field(default=NOOP_TRACER)

    @classmethod
    def from_settings(cls, s: Settings, tracer: Tracer = NOOP_TRACER) -> "PipelineOptions":
        return cls(extraction_model=s.extraction_model, agent_model=s.agent_model,
                   extraction_prompt_version=s.extraction_prompt_version,
                   agent_prompt_version=s.agent_prompt_version, max_tool_calls=s.agent_max_tool_calls,
                   deadline_s=s.agent_deadline_s, tracer=tracer)


def _canonical_category(db: Session, org_id: int, category: str | None) -> str | None:
    if not category:
        return None
    return db.scalar(select(Budget.category).where(Budget.org_id == org_id,
                                                   func.lower(Budget.category) == category.strip().lower()))


def run_extraction(db: Session, req: Request, client: LLMClient, storage: Storage,
                   opts: PipelineOptions) -> ReceiptExtraction | None:
    try:
        data = storage.get(req.s3_key or "")
    except Exception as exc:  # noqa: BLE001
        db.add(Extraction(request_id=req.id, model=client.name, prompt_version=opts.extraction_prompt_version,
                          valid=False, attempts=0, error=f"Could not read receipt file: {exc}"))
        return None
    o = extract_receipt(client, data, req.file_mime or "image/jpeg", prompt_version=opts.extraction_prompt_version,
                        tracer=opts.tracer)
    db.add(Extraction(request_id=req.id, model=o.model, prompt_version=opts.extraction_prompt_version,
                      fields_json=o.fields.model_dump() if o.fields else None, valid=o.fields is not None,
                      attempts=o.attempts, error=o.error, input_tokens=o.usage.input_tokens,
                      output_tokens=o.usage.output_tokens, cost_usd=o.cost_usd, latency_ms=o.latency_ms))
    return o.fields


def run_review(db: Session, req: Request, ex: ReceiptExtraction, client: LLMClient,
               opts: PipelineOptions) -> AgentRun:
    """Agent + guardrail for a request that already has extracted receipt fields."""
    ctx = ToolContext(db=db, request=req, extraction=ex, today=opts.today or date.today())
    try:
        ao = run_agent(client, ctx, prompt_version=opts.agent_prompt_version, mode=opts.mode,
                       max_tool_calls=opts.max_tool_calls, deadline_s=opts.deadline_s, tracer=opts.tracer)
    except Exception as exc:  # noqa: BLE001 - never lose a request
        log.exception("agent crashed for request %s", req.id)
        ao = AgentOutcome(decision=None, error=f"Agent error: {exc}", model=client.name)

    d = ao.decision
    category = _canonical_category(db, req.org_id, d.category if d else None)
    checks = hard_checks(ctx, category)
    final, applied, note = None, False, None
    if d is not None:
        final, applied, note = (apply_guardrail(d.decision, checks) if opts.guardrail
                                else (d.decision, False, None))

    run = AgentRun(
        request_id=req.id, model=ao.model, prompt_version=opts.agent_prompt_version, mode=opts.mode,
        agent_decision=d.decision if d else None, decision=final, guardrail_applied=applied, guardrail_note=note,
        category=category, confidence=d.confidence if d else None,
        reasons_json=[r.model_dump() for r in d.reasons] if d else [], tool_calls_json=ao.tool_calls,
        checks_json=[c.model_dump() for c in checks], reply_draft=d.reply_draft if d else None, error=ao.error,
        input_tokens=ao.usage.input_tokens, output_tokens=ao.usage.output_tokens, cost_usd=ao.cost_usd,
        latency_ms=ao.latency_ms,
    )
    db.add(run)
    req.category = category
    req.status = "ready" if final else "needs_review"
    return run


def process_request(db: Session, request_id: int, *, extractor: LLMClient, agent: LLMClient, storage: Storage,
                    opts: PipelineOptions) -> None:
    req = db.get(Request, request_id)
    if req is None:
        return
    with opts.tracer.observe("process_request", as_type="chain",
                             metadata={"request_id": req.id, "org_id": req.org_id}) as span:
        try:
            req.status = "processing"
            db.commit()
            ex = run_extraction(db, req, extractor, storage, opts)
            if ex is None:
                req.status = "needs_review"
                db.add(AuditEvent(org_id=req.org_id, action="extraction_failed", entity="request", entity_id=req.id))
                db.commit()
                span.update(output={"status": req.status})
                return
            run = run_review(db, req, ex, agent, opts)
            db.add(AuditEvent(org_id=req.org_id, action="agent_run", entity="request", entity_id=req.id,
                              details_json={"decision": run.decision, "guardrail_applied": run.guardrail_applied,
                                            "error": run.error}))
            db.commit()
            span.update(output={"status": req.status, "decision": run.decision})
        except Exception as exc:  # noqa: BLE001
            log.exception("processing failed for request %s", request_id)
            db.rollback()
            req = db.get(Request, request_id)
            if req is not None:
                req.status = "needs_review"
                db.add(AuditEvent(org_id=req.org_id, action="processing_error", entity="request",
                                  entity_id=req.id, details_json={"error": str(exc)[:500]}))
                db.commit()
            span.update(level="ERROR", status_message=str(exc))
    opts.tracer.flush()
