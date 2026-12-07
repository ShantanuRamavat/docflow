from datetime import date

from app.agent.loop import run_agent
from app.agent.tools import ToolContext
from app.extraction.schema import LineItem, ReceiptExtraction
from app.llm.base import LLMResponse, ToolCall, Usage
from app.llm.heuristic import HeuristicClient
from app.models import Budget, Organization, PolicyRule, Request, User


def setup(db, items=None, amount=33.0, attendees=4):
    org = Organization(name="Chess Club", invite_code="ABC")
    db.add(org)
    db.flush()
    u = User(email="m@umd.edu", name="Maya Lee", org_id=org.id)
    db.add(u)
    db.add_all([Budget(org_id=org.id, category="Events & Food", allocated=500),
                Budget(org_id=org.id, category="Supplies", allocated=100),
                PolicyRule(org_id=org.id, rule_type="banned_item_types", params_json={"types": ["alcohol"]}),
                PolicyRule(org_id=org.id, rule_type="food_cap_per_attendee", params_json={"max_per_person": 15})])
    db.flush()
    req = Request(org_id=org.id, member_id=u.id, purpose="Snacks for weekly meeting", event="Weekly meeting",
                  amount_claimed=amount, attendees=attendees, status="processing")
    db.add(req)
    db.commit()
    ex = ReceiptExtraction(vendor="Giant", date="2026-11-28", subtotal=30, tax=3, total=33,
                           line_items=items or [LineItem(description="chips", amount=30, item_type="food")])
    return ToolContext(db=db, request=req, extraction=ex, today=date(2026, 12, 1))


def test_heuristic_approves_clean(db):
    out = run_agent(HeuristicClient(), setup(db), prompt_version="decision_v1")
    assert out.error is None and out.decision.decision == "approve"
    assert out.decision.category == "Events & Food"
    assert {c["name"] for c in out.tool_calls} >= {"check_policy", "find_duplicates", "get_budget"}


def test_heuristic_rejects_alcohol(db):
    items = [LineItem(description="wine", amount=30, item_type="alcohol")]
    out = run_agent(HeuristicClient(), setup(db, items=items), prompt_version="decision_v1")
    assert out.decision.decision == "reject"


class Scripted:
    name = "scripted"

    def __init__(self, responses):
        self.responses = list(responses)

    def generate(self, **_):
        calls = self.responses.pop(0)
        return LLMResponse(text=None, tool_calls=calls, usage=Usage(10, 5), model="scripted", latency_ms=1)


def call(name, **args):
    return ToolCall(id=name + str(len(args)), name=name, args=args)


GOOD = {"decision": "approve", "category": "Supplies", "confidence": "high", "reply_draft": "Hi!",
        "reasons": [{"point": "ok", "source": "check_policy", "evidence": "all pass"}]}


def test_tool_call_limit(db):
    client = Scripted([[call("get_budget", category="Supplies")]] * 10)
    out = run_agent(client, setup(db), prompt_version="decision_v1", max_tool_calls=6)
    assert out.decision is None and "tool-call limit" in out.error


def test_uncited_tool_is_rejected_then_fixed(db):
    client = Scripted([[call("submit_decision", **GOOD)],
                       [call("check_policy", request_id=1)],
                       [call("submit_decision", **GOOD)]])
    out = run_agent(client, setup(db), prompt_version="decision_v1")
    assert out.error is None and out.decision.decision == "approve"


def test_invalid_twice_fails(db):
    bad = {"decision": "maybe"}
    out = run_agent(Scripted([[call("submit_decision", **bad)], [call("submit_decision", **bad)]]), setup(db),
                    prompt_version="decision_v1")
    assert out.decision is None and "invalid decision twice" in out.error


def test_check_policy_scoped_to_request(db):
    ctx = setup(db)
    from app.agent.tools import run_tool
    assert "error" in run_tool(ctx, "check_policy", {"request_id": 999})
    assert "error" in run_tool(ctx, "get_member_history", {"member_id": 999})
