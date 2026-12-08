"""Invoice schema, version 1.

Every field may be `None`. When a field is `None`, `null_reasons` says why, keyed
by its dotted path (for example `"due_date"` or `"payment.account_number"`).
Values are never guessed. Money is `Decimal`, never `float`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION: Literal[1] = 1


class NullReason(StrEnum):
    NOT_PRESENT = "not_present"  # the document does not contain this field
    UNREADABLE = "unreadable"  # present but cannot be read reliably
    CONFLICT = "conflict"  # the document shows two different values


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Vendor(_Model):
    name: str | None = None
    npwp: str | None = Field(default=None, description="Digits only, 15 or 16 digits")
    address: str | None = None


class LineItem(_Model):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None


class Tax(_Model):
    rate: Decimal | None = Field(default=None, description="Percent, e.g. 12 for 12%")
    base: Decimal | None = Field(
        default=None, description="Tax base (DPP) the rate is applied to, if shown"
    )
    amount: Decimal | None = None


class Payment(_Model):
    bank_name: str | None = None
    account_number: str | None = Field(default=None, description="Sensitive. Digits only.")


class Invoice(_Model):
    schema_version: Literal[1] = SCHEMA_VERSION
    vendor: Vendor = Vendor()
    buyer_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default="IDR", description="ISO 4217 code")
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Decimal | None = None
    discount: Decimal | None = None
    tax: Tax = Tax()
    other_charges: Decimal | None = Field(
        default=None, description="Service charge, stamp duty, rounding: added to the total"
    )
    total: Decimal | None = None
    payment: Payment = Payment()
    null_reasons: dict[str, NullReason] = Field(default_factory=dict)


# Fields that must all be `high` confidence for auto-approval (PRD defaults).
REQUIRED_FIELDS: tuple[str, ...] = (
    "vendor.name",
    "invoice_number",
    "invoice_date",
    "currency",
    "subtotal",
    "tax.amount",
    "total",
)

# Fields that must be `high` when the document has a value for them (PRD defaults):
# payment depends on the account number, but many receipts have none.
REQUIRED_WHEN_PRESENT: tuple[str, ...] = ("payment.account_number",)

# Scalar fields compared one by one in evaluation, in display order.
SCALAR_FIELDS: tuple[str, ...] = (
    "vendor.name",
    "vendor.npwp",
    "vendor.address",
    "buyer_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "discount",
    "tax.rate",
    "tax.base",
    "tax.amount",
    "other_charges",
    "total",
    "payment.bank_name",
    "payment.account_number",
)

AMOUNT_FIELDS: frozenset[str] = frozenset(
    {"subtotal", "discount", "tax.base", "tax.amount", "other_charges", "total"}
)


def get_path(invoice: Invoice, path: str) -> object:
    """Read a dotted path such as `"tax.amount"`."""
    obj: object = invoice
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


def json_schema() -> dict[str, object]:
    """JSON Schema of the invoice, used to constrain model output."""
    return Invoice.model_json_schema()
