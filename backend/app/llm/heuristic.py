"""A deterministic, rules-only stand-in for an LLM that speaks the same tool-calling protocol.

Used as the no-API-key default for local development, in unit tests, and as the
"rules only" baseline in evals. It cannot read receipts or judge whether a purpose fits."""

import json
import re
import uuid
from typing import Any

from app.llm.base import LLMError, LLMResponse, Message, ToolCall, ToolSpec, Usage

TYPE_WORDS = {
    "food": {"food", "events", "event", "meeting", "meetings", "social", "meals", "hospitality", "programming"},
    "alcohol": {"social", "events", "event"},
    "travel": {"travel", "transportation", "conference", "conferences", "trips"},
    "lodging": {"travel", "conference", "conferences", "lodging"},
    "supplies": {"supplies", "operations", "office", "general", "admin"},
    "equipment": {"equipment", "operations", "supplies"},
    "printing": {"marketing", "publicity", "printing", "outreach"},
    "services": {"operations", "services", "fees", "general"},
    "gift": {"prizes", "gifts", "events", "event"},
    "other": {"general", "operations", "misc", "miscellaneous"},
}


def _words(s: str | None) -> set[str]:
    return set(re.findall(r"[a-z]+", (s or "").lower()))


def guess_category(context: dict[str, Any]) -> str | None:
    cats: list[str] = context.get("budget_categories") or []
    if not cats:
        return None
    req, rec = context.get("request") or {}, context.get("receipt") or {}
    by_type: dict[str, float] = {}
    for it in rec.get("line_items") or []:
        by_type[it["item_type"]] = by_type.get(it["item_type"], 0) + float(it.get("amount") or 0)
    main = max(by_type, key=lambda k: by_type[k]) if by_type else None
    text = _words(req.get("purpose")) | _words(req.get("event"))

    def score(cat: str) -> float:
        cw = _words(cat)
        return 2 * len(cw & TYPE_WORDS.get(main or "", set())) + len(cw & text)

    best = max(cats, key=score)
    return best if score(best) > 0 else cats[0]


def parse_context(messages: list[Message]) -> dict[str, Any]:
    first = next(m.text for m in messages if m.role == "user" and m.text)
    m = re.search(r"```json\n(.*?)\n```", first, re.S)
    if not m:
        raise LLMError("heuristic client could not find the request context")
    return json.loads(m.group(1))


def _call(name: str, **args: Any) -> ToolCall:
    return ToolCall(id=uuid.uuid4().hex[:12], name=name, args=args)


class HeuristicClient:
    name = "heuristic"
    model = "heuristic"

    def generate(self, *, system: str, messages: list[Message], tools: list[ToolSpec] | None = None,
                 force_tool: bool = False, json_schema: dict[str, Any] | None = None,
                 temperature: float = 0.0) -> LLMResponse:
        if json_schema is not None:
            raise LLMError("The heuristic client cannot read receipts; configure a vision model.")
        ctx = parse_context(messages)
        names = {t.name for t in tools or []}
        results = {m.tool_name: m.tool_result for m in messages if m.role == "tool"}
        rec, req = ctx.get("receipt") or {}, ctx["request"]

        if "check_policy" in names and not results:
            calls = [_call("check_policy", request_id=req["request_id"]),
                     _call("find_duplicates", vendor=rec.get("vendor") or "", date=rec.get("date") or "",
                           total=rec.get("total") or 0),
                     _call("get_member_history", member_id=req["member_id"])]
            cat = guess_category(ctx)
            if cat:
                calls.append(_call("get_budget", category=cat))
            return self._resp(calls)
        return self._resp([_call("submit_decision", **self._decide(ctx, results))])

    def _decide(self, ctx: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
        reasons, reject, info = [], False, False
        for c in (results.get("check_policy") or {}).get("checks", []):
            if c["status"] == "fail":
                reasons.append({"point": c["name"] + " failed", "source": "check_policy", "evidence": c["detail"]})
                reject |= c["action_if_failed"] == "reject"
                info |= c["action_if_failed"] == "needs_info"
        dups = (results.get("find_duplicates") or {}).get("matches") or []
        if dups:
            reject = True
            reasons.append({"point": "Possible duplicate submission", "source": "find_duplicates",
                            "evidence": f"Matches request #{dups[0]['request_id']} ({dups[0]['match_reason']})"})
        budget = results.get("get_budget") or {}
        if budget and not budget.get("error") and not budget.get("fits_in_budget", True):
            info = True
            reasons.append({"point": "Claim exceeds remaining budget", "source": "get_budget",
                            "evidence": f"${budget['this_claim']:.2f} claimed, ${budget['remaining']:.2f} remaining"})
        decision = "reject" if reject else "needs_info" if info else "approve"
        if decision == "approve":
            reasons.append({"point": "All checks passed", "source": "check_policy" if "check_policy" in results
                            else "request", "evidence": "No failed checks"})
        name = ((ctx["request"].get("member_name") or "there").split() or ["there"])[0]
        replies = {
            "approve": f"Hi {name}, your reimbursement request has been recommended for approval. "
                       "The treasurer will confirm shortly.",
            "reject": f"Hi {name}, unfortunately we can't reimburse this request: "
                      f"{reasons[0]['evidence']}",
            "needs_info": f"Hi {name}, we need a bit more before we can reimburse this: "
                          f"{reasons[0]['evidence']} Please update and resubmit.",
        }
        return {"decision": decision, "category": budget.get("category") or guess_category(ctx),
                "reasons": reasons, "reply_draft": replies[decision],
                "confidence": "high" if decision != "approve" or len(results) >= 3 else "low"}

    def _resp(self, calls: list[ToolCall]) -> LLMResponse:
        return LLMResponse(text=None, tool_calls=calls, usage=Usage(), model="heuristic", latency_ms=0)
