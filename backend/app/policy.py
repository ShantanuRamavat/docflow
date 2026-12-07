"""Org spending rules: structured settings that code evaluates exactly."""

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter

from app.checks import Action, Check, money, parse_date
from app.extraction.schema import ITEM_TYPES, ReceiptExtraction


class FoodCap(BaseModel):
    rule_type: Literal["food_cap_per_attendee"] = "food_cap_per_attendee"
    max_per_person: float = Field(gt=0)


class BannedItems(BaseModel):
    rule_type: Literal["banned_item_types"] = "banned_item_types"
    types: list[str] = Field(min_length=1)


class MaxReceiptAge(BaseModel):
    rule_type: Literal["max_receipt_age_days"] = "max_receipt_age_days"
    days: int = Field(gt=0)


class PreapprovalAbove(BaseModel):
    rule_type: Literal["preapproval_above"] = "preapproval_above"
    amount: float = Field(gt=0)


class MaxPerRequest(BaseModel):
    rule_type: Literal["max_amount_per_request"] = "max_amount_per_request"
    amount: float = Field(gt=0)


RuleParams = Annotated[FoodCap | BannedItems | MaxReceiptAge | PreapprovalAbove | MaxPerRequest,
                       Field(discriminator="rule_type")]
_adapter: TypeAdapter[Any] = TypeAdapter(RuleParams)

# What a failure means; the guardrail and the eval labels both use this.
RULE_ACTIONS: dict[str, Action] = {
    "food_cap_per_attendee": "needs_info",
    "banned_item_types": "reject",
    "max_receipt_age_days": "reject",
    "preapproval_above": "needs_info",
    "max_amount_per_request": "reject",
}

RULE_CATALOG = [
    {"rule_type": "food_cap_per_attendee", "label": "Food cap per attendee",
     "params": {"max_per_person": "number"}, "action_if_failed": "needs_info"},
    {"rule_type": "banned_item_types", "label": "Banned item types",
     "params": {"types": {"multi_select": ITEM_TYPES}}, "action_if_failed": "reject"},
    {"rule_type": "max_receipt_age_days", "label": "Maximum receipt age (days)",
     "params": {"days": "integer"}, "action_if_failed": "reject"},
    {"rule_type": "preapproval_above", "label": "Pre-approval required above",
     "params": {"amount": "number"}, "action_if_failed": "needs_info"},
    {"rule_type": "max_amount_per_request", "label": "Maximum per request",
     "params": {"amount": "number"}, "action_if_failed": "reject"},
]


def parse_rule(rule_type: str, params: dict[str, Any]) -> Any:
    return _adapter.validate_python({**params, "rule_type": rule_type})


def evaluate_rule(rule: Any, ex: ReceiptExtraction, amount_claimed: float, attendees: int | None,
                  preapproval_ref: str | None, submitted: date) -> Check:
    rt = rule.rule_type
    action = RULE_ACTIONS[rt]
    base = {"id": rt, "source": "policy", "action_if_failed": action}

    if isinstance(rule, FoodCap):
        name = f"Food at most {money(rule.max_per_person)} per attendee"
        food = round(sum(i.amount for i in ex.line_items if i.item_type == "food"), 2)
        if food == 0:
            return Check(**base, name=name, status="skip", detail="No food items on the receipt.")
        if not attendees:
            return Check(**base, name=name, status="fail",
                         detail=f"Receipt has {money(food)} of food but no attendee count was given.")
        per = round(food / attendees, 2)
        ok = per <= rule.max_per_person + 0.005
        return Check(**base, name=name, status="pass" if ok else "fail",
                     detail=f"{money(food)} food / {attendees} attendees = {money(per)} per person "
                            f"(cap {money(rule.max_per_person)}; max reimbursable "
                            f"{money(rule.max_per_person * attendees)}).")

    if isinstance(rule, BannedItems):
        banned = {t.lower() for t in rule.types}
        name = f"No banned items ({', '.join(sorted(banned))})"
        hits = [i for i in ex.line_items if i.item_type in banned]
        if hits:
            listing = "; ".join(f"{i.description} ({i.item_type}, {money(i.amount)})" for i in hits)
            return Check(**base, name=name, status="fail", detail=f"Banned items found: {listing}.")
        return Check(**base, name=name, status="pass", detail="No banned item types on the receipt.")

    if isinstance(rule, MaxReceiptAge):
        name = f"Receipt at most {rule.days} days old"
        d = parse_date(ex.date)
        if d is None:
            return Check(**base, name=name, status="fail", detail="Receipt date is unreadable, age unknown.")
        age = (submitted - d).days
        return Check(**base, name=name, status="pass" if age <= rule.days else "fail",
                     detail=f"Receipt dated {d}, submitted {submitted}: {age} days old (limit {rule.days}).")

    if isinstance(rule, PreapprovalAbove):
        name = f"Pre-approval needed above {money(rule.amount)}"
        if amount_claimed <= rule.amount:
            return Check(**base, name=name, status="pass",
                         detail=f"Claim {money(amount_claimed)} is under the pre-approval threshold.")
        if preapproval_ref and preapproval_ref.strip():
            return Check(**base, name=name, status="pass",
                         detail=f"Claim {money(amount_claimed)} has pre-approval reference '{preapproval_ref}'.")
        return Check(**base, name=name, status="fail",
                     detail=f"Claim {money(amount_claimed)} is above {money(rule.amount)} with no pre-approval.")

    if isinstance(rule, MaxPerRequest):
        name = f"Claim at most {money(rule.amount)}"
        ok = amount_claimed <= rule.amount + 0.005
        return Check(**base, name=name, status="pass" if ok else "fail",
                     detail=f"Claimed {money(amount_claimed)} (limit {money(rule.amount)}).")

    raise ValueError(f"unknown rule {rt}")


def evaluate_rules(rules: list[tuple[str, dict[str, Any]]], ex: ReceiptExtraction, amount_claimed: float,
                   attendees: int | None, preapproval_ref: str | None, submitted: date) -> list[Check]:
    return [evaluate_rule(parse_rule(rt, params), ex, amount_claimed, attendees, preapproval_ref, submitted)
            for rt, params in rules]
