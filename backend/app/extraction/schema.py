from typing import Literal

from pydantic import BaseModel, Field

ItemType = Literal["food", "alcohol", "supplies", "travel", "lodging", "equipment", "services",
                   "printing", "gift", "other"]
ITEM_TYPES: list[str] = list(ItemType.__args__)  # type: ignore[attr-defined]


class LineItem(BaseModel):
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float = Field(description="Line total in the receipt currency")
    item_type: ItemType


class ReceiptExtraction(BaseModel):
    vendor: str | None = Field(None, description="Merchant name as printed")
    date: str | None = Field(None, description="Purchase date as YYYY-MM-DD")
    receipt_number: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    tip: float | None = None
    total: float | None = None
    currency: str | None = "USD"
    payment_method: str | None = Field(None, description="e.g. visa ****1234, cash, debit")
    line_items: list[LineItem] = Field(default_factory=list)
