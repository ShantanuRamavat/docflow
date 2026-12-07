from typing import Literal

from pydantic import BaseModel, Field

from app.llm.base import ToolSpec
from app.llm.schema_utils import inline_refs

DecisionLabel = Literal["approve", "reject", "needs_info"]
ReasonSource = Literal["get_budget", "check_policy", "find_duplicates", "get_member_history", "receipt", "request"]


class Reason(BaseModel):
    point: str = Field(description="One short reason")
    source: ReasonSource = Field(description="Tool or input this reason is based on")
    evidence: str = Field(description="The specific fact from that source, e.g. '$12.40 per person, cap $10.00'")


class AgentDecision(BaseModel):
    decision: DecisionLabel
    category: str | None = Field(description="Budget category, exactly as named in the org's list")
    reasons: list[Reason] = Field(min_length=1)
    reply_draft: str = Field(description="Message to the member")
    confidence: Literal["high", "medium", "low"]


SUBMIT_DECISION = ToolSpec(
    "submit_decision",
    "Submit your final recommendation. Call exactly once, after using your tools.",
    inline_refs(AgentDecision.model_json_schema()),
)
