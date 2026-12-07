from datetime import date

from app.checks import basic_checks
from app.extraction.schema import LineItem, ReceiptExtraction
from app.guardrail import apply_guardrail
from app.policy import evaluate_rules

TODAY = date(2026, 12, 1)


def rx(**kw) -> ReceiptExtraction:
    base = dict(vendor="Shop", date="2026-11-25", subtotal=30.0, tax=3.0, total=33.0,
                line_items=[LineItem(description="snacks", amount=30.0, item_type="food")])
    base.update(kw)
    return ReceiptExtraction(**base)


def by_id(checks):
    return {c.id: c for c in checks}


def test_basic_checks_pass():
    c = by_id(basic_checks(rx(), 33.0, TODAY))
    assert all(x.status in ("pass", "skip") for x in c.values())


def test_basic_checks_catch_math_and_overclaim():
    c = by_id(basic_checks(rx(total=40.0), 41.0, TODAY))
    assert c["total_math"].status == "fail"
    assert c["claim_within_total"].status == "fail"
    c = by_id(basic_checks(rx(subtotal=25.0, total=28.0), 28.0, TODAY))
    assert c["items_sum"].status == "fail"


def test_future_and_missing_date():
    assert by_id(basic_checks(rx(date="2027-01-05"), 33, TODAY))["date_valid"].status == "fail"
    assert by_id(basic_checks(rx(date=None), 33, TODAY))["date_valid"].status == "fail"


def run(rules, ex=None, claimed=33.0, attendees=4, pre=None):
    return by_id(evaluate_rules(rules, ex or rx(), claimed, attendees, pre, TODAY))


def test_food_cap():
    assert run([("food_cap_per_attendee", {"max_per_person": 10})], attendees=3)["food_cap_per_attendee"].status == "pass"
    c = run([("food_cap_per_attendee", {"max_per_person": 5})], attendees=3)["food_cap_per_attendee"]
    assert c.status == "fail" and c.action_if_failed == "needs_info" and "$10.00 per person" in c.detail
    assert run([("food_cap_per_attendee", {"max_per_person": 5})], attendees=None)["food_cap_per_attendee"].status == "fail"


def test_banned_items_reject():
    ex = rx(line_items=[LineItem(description="IPA 6pk", amount=12.0, item_type="alcohol"),
                        LineItem(description="chips", amount=18.0, item_type="food")])
    c = run([("banned_item_types", {"types": ["alcohol"]})], ex=ex)["banned_item_types"]
    assert c.status == "fail" and c.action_if_failed == "reject" and "IPA" in c.detail


def test_receipt_age_and_preapproval_and_max():
    assert run([("max_receipt_age_days", {"days": 3})])["max_receipt_age_days"].status == "fail"
    assert run([("max_receipt_age_days", {"days": 30})])["max_receipt_age_days"].status == "pass"
    assert run([("preapproval_above", {"amount": 20})])["preapproval_above"].status == "fail"
    assert run([("preapproval_above", {"amount": 20})], pre="EB-12")["preapproval_above"].status == "pass"
    assert run([("max_amount_per_request", {"amount": 30})])["max_amount_per_request"].status == "fail"


def test_guardrail_blocks_approval():
    checks = evaluate_rules([("banned_item_types", {"types": ["food"]})], rx(), 33, 4, None, TODAY)
    assert apply_guardrail("approve", checks)[0] == "reject"
    checks = evaluate_rules([("food_cap_per_attendee", {"max_per_person": 1})], rx(), 33, 4, None, TODAY)
    final, applied, note = apply_guardrail("approve", checks)
    assert final == "needs_info" and applied and note
    assert apply_guardrail("needs_info", checks) == ("needs_info", False, None)
    ok = evaluate_rules([("food_cap_per_attendee", {"max_per_person": 100})], rx(), 33, 4, None, TODAY)
    assert apply_guardrail("approve", ok) == ("approve", False, None)
