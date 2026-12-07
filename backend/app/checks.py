"""Exact checks done in code. The LLM never does arithmetic that matters."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.extraction.schema import ReceiptExtraction

TOLERANCE = 0.05  # dollars; covers rounding on printed receipts

Action = Literal["reject", "needs_info"]


class Check(BaseModel):
    id: str
    name: str
    source: Literal["receipt", "policy", "duplicates", "budget"]
    status: Literal["pass", "fail", "skip"]
    detail: str
    action_if_failed: Action = "needs_info"

    @property
    def failed(self) -> bool:
        return self.status == "fail"


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def money(x: float) -> str:
    return f"${x:,.2f}"


def basic_checks(ex: ReceiptExtraction, amount_claimed: float, today: date) -> list[Check]:
    checks: list[Check] = []

    if ex.total is None:
        checks.append(Check(id="total_present", name="Receipt total readable", source="receipt", status="fail",
                            detail="No total could be read from the receipt."))
    else:
        checks.append(Check(id="total_present", name="Receipt total readable", source="receipt", status="pass",
                            detail=f"Total {money(ex.total)}."))

    items_sum = round(sum(i.amount for i in ex.line_items), 2)
    if not ex.line_items or ex.subtotal is None:
        checks.append(Check(id="items_sum", name="Line items add up to subtotal", source="receipt", status="skip",
                            detail="No itemized lines or no subtotal to compare."))
    elif abs(items_sum - ex.subtotal) <= TOLERANCE:
        checks.append(Check(id="items_sum", name="Line items add up to subtotal", source="receipt", status="pass",
                            detail=f"Items {money(items_sum)} = subtotal {money(ex.subtotal)}."))
    else:
        checks.append(Check(id="items_sum", name="Line items add up to subtotal", source="receipt", status="fail",
                            detail=f"Items add to {money(items_sum)} but subtotal is {money(ex.subtotal)}."))

    if ex.subtotal is None or ex.total is None:
        checks.append(Check(id="total_math", name="Subtotal + tax (+ tip) = total", source="receipt", status="skip",
                            detail="Subtotal or total missing."))
    else:
        expected = round(ex.subtotal + (ex.tax or 0) + (ex.tip or 0), 2)
        ok = abs(expected - ex.total) <= TOLERANCE
        checks.append(Check(
            id="total_math", name="Subtotal + tax (+ tip) = total", source="receipt",
            status="pass" if ok else "fail",
            detail=f"{money(ex.subtotal)} + tax {money(ex.tax or 0)} + tip {money(ex.tip or 0)} = {money(expected)}; "
                   f"receipt total {money(ex.total)}.",
        ))

    d = parse_date(ex.date)
    if d is None:
        checks.append(Check(id="date_valid", name="Receipt date valid", source="receipt", status="fail",
                            detail=f"Date '{ex.date}' is missing or unreadable."))
    elif d > today:
        checks.append(Check(id="date_valid", name="Receipt date valid", source="receipt", status="fail",
                            detail=f"Date {d} is in the future."))
    elif d.year < 2000:
        checks.append(Check(id="date_valid", name="Receipt date valid", source="receipt", status="fail",
                            detail=f"Date {d} is implausible."))
    else:
        checks.append(Check(id="date_valid", name="Receipt date valid", source="receipt", status="pass",
                            detail=f"Dated {d}."))

    if ex.total is not None:
        ok = amount_claimed <= ex.total + 0.01
        checks.append(Check(
            id="claim_within_total", name="Amount claimed not above receipt total", source="receipt",
            status="pass" if ok else "fail",
            detail=f"Claimed {money(amount_claimed)} vs receipt total {money(ex.total)}.",
        ))
    return checks
