"""Hand-written tool-calling loop (no framework): the model calls tools until it submits a decision."""

import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import select

from app.agent.schema import SUBMIT_DECISION, AgentDecision
from app.agent.tools import TOOL_SPECS, ToolContext, budget_categories, budget_status, run_tool
from app.llm.base import LLMClient, LLMError, Message, Usage
from app.models import Extraction, PolicyRule, Request
from app.prompts import load_prompt
from app.tracing import NOOP_TRACER, Tracer

Mode = Literal["tools", "stuffed"]
NON_TOOL_SOURCES = {"receipt", "request"}


@dataclass
class AgentOutcome:
    decision: AgentDecision | None
    error: str | None
    model: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    cost_usd: float = 0.0
    latency_ms: int = 0


def _request_block(ctx: ToolContext) -> dict[str, Any]:
    r = ctx.request
    return {
        "request": {"request_id": r.id, "member_id": r.member_id, "member_name": r.member.name if r.member else None,
                    "purpose": r.purpose, "event": r.event, "amount_claimed": r.amount_claimed,
                    "attendees": r.attendees, "preapproval_ref": r.preapproval_ref,
                    "submitted": ctx.submitted.isoformat()},
        "receipt": ctx.extraction.model_dump() if ctx.extraction else None,
        "budget_categories": budget_categories(ctx.db, ctx.org_id),
    }


def build_context(ctx: ToolContext, mode: Mode) -> str:
    block = _request_block(ctx)
    if mode == "stuffed":
        db = ctx.db
        block["spending_rules"] = [{"rule_type": p.rule_type, **p.params_json} for p in db.scalars(
            select(PolicyRule).where(PolicyRule.org_id == ctx.org_id, PolicyRule.enabled.is_(True)))]
        block["budgets"] = [
            {k: v for k, v in (budget_status(db, ctx.org_id, c, ctx.request.id) or {}).items() if k != "remaining"}
            for c in block["budget_categories"]]
        recent = db.execute(
            select(Request, Extraction).join(Extraction, Extraction.request_id == Request.id)
            .where(Request.org_id == ctx.org_id, Request.id != ctx.request.id, Extraction.valid.is_(True))
            .order_by(Request.id.desc()).limit(60)).all()
        block["recent_org_requests"] = [
            {"request_id": r.id, "member_id": r.member_id, "status": r.status, "amount": r.amount_claimed,
             "vendor": (e.fields_json or {}).get("vendor"), "date": (e.fields_json or {}).get("date"),
             "total": (e.fields_json or {}).get("total"),
             "receipt_number": (e.fields_json or {}).get("receipt_number")} for r, e in recent]
        block["member_history"] = [x for x in block["recent_org_requests"]
                                   if x["member_id"] == ctx.request.member_id]
    return (f"Today is {ctx.today.isoformat()}.\n\nRequest context:\n```json\n"
            f"{json.dumps(block, indent=1, default=str)}\n```\n\nReview this request.")


def _check_sources(d: AgentDecision, called: set[str]) -> str | None:
    bad = sorted({r.source for r in d.reasons if r.source not in NON_TOOL_SOURCES and r.source not in called})
    if bad:
        return f"Reasons cite tools you did not call: {', '.join(bad)}. Cite only tools you called."
    return None


def run_agent(client: LLMClient, ctx: ToolContext, *, prompt_version: str, mode: Mode = "tools",
              max_tool_calls: int = 6, deadline_s: float = 120.0, tracer: Tracer = NOOP_TRACER) -> AgentOutcome:
    system = load_prompt(prompt_version)
    tools = (TOOL_SPECS + [SUBMIT_DECISION]) if mode == "tools" else [SUBMIT_DECISION]
    messages = [Message(role="user", text=build_context(ctx, mode))]
    out = AgentOutcome(decision=None, error=None, model=client.name)
    n_tools = 0
    bad_submits = 0
    start = time.perf_counter()

    def finish(error: str | None = None, decision: AgentDecision | None = None) -> AgentOutcome:
        out.error, out.decision = error, decision
        out.latency_ms = int((time.perf_counter() - start) * 1000)
        return out

    for step in range(max_tool_calls + 4):
        if time.perf_counter() - start > deadline_s:
            return finish("Agent timed out.")
        with tracer.observe(f"agent.llm.step{step}", as_type="generation", model=client.name,
                            version=prompt_version) as gen:
            try:
                resp = client.generate(system=system, messages=messages, tools=tools, force_tool=True)
            except LLMError as exc:
                gen.update(level="ERROR", status_message=str(exc))
                return finish(f"Model call failed: {exc}")
            gen.update(output={"text": resp.text, "tool_calls": [c.__dict__ for c in resp.tool_calls]},
                       usage_details={"input": resp.usage.input_tokens, "output": resp.usage.output_tokens},
                       cost_details={"total": resp.cost_usd})
        out.usage += resp.usage
        out.cost_usd = round(out.cost_usd + resp.cost_usd, 6)
        messages.append(Message(role="assistant", text=resp.text, tool_calls=resp.tool_calls, raw=resp.raw))

        if not resp.tool_calls:
            messages.append(Message(role="user", text="Use a tool, or call submit_decision with your decision."))
            continue

        for call in resp.tool_calls:
            if call.name == SUBMIT_DECISION.name:
                try:
                    decision = AgentDecision.model_validate(call.args)
                    problem = _check_sources(decision, set(ctx.called))
                except ValidationError as exc:
                    decision, problem = None, f"Invalid decision: {exc.errors(include_url=False)}"
                if problem is None and decision is not None:
                    out.tool_calls.append({"name": call.name, "args": call.args, "step": step})
                    return finish(decision=decision)
                bad_submits += 1
                if bad_submits >= 2:
                    return finish(f"Agent returned an invalid decision twice: {problem}")
                messages.append(Message(role="tool", tool_call_id=call.id, tool_name=call.name,
                                        tool_result={"error": problem}))
                continue

            n_tools += 1
            if n_tools > max_tool_calls or mode == "stuffed":
                return finish(f"Agent exceeded the tool-call limit ({max_tool_calls})." if mode == "tools"
                              else f"Agent called unavailable tool {call.name}.")
            t0 = time.perf_counter()
            with tracer.observe(f"tool.{call.name}", as_type="tool", input=call.args) as span:
                result = run_tool(ctx, call.name, call.args)
                span.update(output=result)
            out.tool_calls.append({"name": call.name, "args": call.args, "result": result, "step": step,
                                   "latency_ms": int((time.perf_counter() - t0) * 1000)})
            messages.append(Message(role="tool", tool_call_id=call.id, tool_name=call.name, tool_result=result))

    return finish("Agent did not submit a decision.")
