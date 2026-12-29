from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    quantity: float = Field(description="Number of units purchased")
    price: float = Field(description="Total price for this line item")


class Receipt(BaseModel):
    company: str = Field(
        description="Exact store/vendor name as printed on the receipt (do not autocorrect)"
    )
    date: str = Field(
        description="Date only (no time), normalized to YYYY-MM-DD when possible"
    )
    address: str = Field(description="Full store address as printed on the receipt")
    subtotal: float | None = Field(
        default=None, description="Subtotal before tax/rounding, if shown"
    )
    tax: float | None = Field(
        default=None, description="Tax amount if shown; null if not listed"
    )
    total: float = Field(description="Final total amount paid")
    line_items: list[LineItem] = Field(
        default_factory=list, description="Purchased items listed on the receipt"
    )
