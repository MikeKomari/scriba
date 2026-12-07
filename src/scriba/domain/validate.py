"""Validation rules. Code, not the model, decides whether numbers add up.

Each rule returns a `Check` with status `pass`, `fail` or `skipped`. A rule is
`skipped` when a value it needs is missing; a skipped check is NOT a pass, and
routing (Phase 3) treats it as not passed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from scriba.domain.normalize import KNOWN_CURRENCIES, normalize_npwp
from scriba.domain.schema import Invoice
from scriba.domain.tax import TaxRules


class Status(StrEnum):
    PASS = "pass"  # noqa: S105 (a check status, not a password)
    FAIL = "fail"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class Check:
    rule: str
    status: Status
    fields: tuple[str, ...]  # fields this rule involves (for confidence and re-checks)
    message: str


def _tolerance(inv: Invoice, rules: TaxRules) -> Decimal:
    """Rounding tolerance: Rp1 for rupiah, one cent otherwise."""
    return rules.rounding_tolerance if (inv.currency or "IDR") == "IDR" else Decimal("0.01")


def _close(a: Decimal, b: Decimal, tol: Decimal) -> bool:
    return abs(a - b) <= tol


def check_line_items_sum(inv: Invoice, rules: TaxRules) -> Check:
    fields = ("line_items", "subtotal")
    amounts = [i.amount for i in inv.line_items]
    if not amounts or inv.subtotal is None or any(a is None for a in amounts):
        return Check("line_items_sum", Status.SKIPPED, fields, "line amounts or subtotal missing")
    total = sum((a for a in amounts if a is not None), Decimal(0))
    tol = _tolerance(inv, rules) * len(amounts)
    if _close(total, inv.subtotal, tol):
        return Check("line_items_sum", Status.PASS, fields, "line items add up to the subtotal")
    return Check(
        "line_items_sum", Status.FAIL, fields,
        f"line items add up to {total}, subtotal says {inv.subtotal}",
    )  # fmt: skip


def check_line_item_math(inv: Invoice, rules: TaxRules) -> Check:
    fields = ("line_items",)
    rows = [
        (n, i.quantity, i.unit_price, i.amount)
        for n, i in enumerate(inv.line_items, 1)
        if i.quantity is not None and i.unit_price is not None and i.amount is not None
    ]
    if not rows:
        return Check("line_item_math", Status.SKIPPED, fields, "no complete line items")
    tol = _tolerance(inv, rules)
    bad = [n for n, q, u, a in rows if not _close(q * u, a, tol)]
    if bad:
        return Check(
            "line_item_math", Status.FAIL, fields,
            f"quantity x unit price != amount on line(s) {', '.join(map(str, bad))}",
        )  # fmt: skip
    return Check(
        "line_item_math", Status.PASS, fields, "every line: quantity x unit price = amount"
    )


def check_total(inv: Invoice, rules: TaxRules) -> Check:
    fields = ("subtotal", "discount", "tax.amount", "other_charges", "total")
    if inv.subtotal is None or inv.total is None or inv.tax.amount is None:
        return Check("total_math", Status.SKIPPED, fields, "subtotal, tax or total missing")
    expected = inv.subtotal - (inv.discount or 0) + inv.tax.amount + (inv.other_charges or 0)
    if _close(expected, inv.total, _tolerance(inv, rules)):
        return Check(
            "total_math", Status.PASS, fields, "subtotal - discount + tax + other charges = total"
        )
    return Check(
        "total_math", Status.FAIL, fields,
        f"subtotal - discount + tax + other charges = {expected}, total says {inv.total}",
    )  # fmt: skip


def check_tax(inv: Invoice, rules: TaxRules) -> Check:
    fields = ("tax.rate", "tax.base", "tax.amount", "subtotal", "discount", "invoice_date")
    if inv.subtotal is None or inv.tax.amount is None or inv.invoice_date is None:
        return Check("tax_rate", Status.SKIPPED, fields, "subtotal, tax amount or date missing")
    allowed = rules.allowed_on(inv.invoice_date)
    if not allowed:
        return Check("tax_rate", Status.FAIL, fields, f"no PPN rule for {inv.invoice_date}")
    net = inv.subtotal - (inv.discount or 0)
    tol = _tolerance(inv, rules)
    for rule in allowed:
        if inv.tax.rate is not None and inv.tax.rate != rule.rate:
            continue
        base = rule.base_for(net)
        if inv.tax.base is not None and not _close(inv.tax.base, base, tol):
            continue
        used_base = inv.tax.base if inv.tax.base is not None else base
        if _close(used_base * rule.rate / 100, inv.tax.amount, tol):
            return Check(
                "tax_rate", Status.PASS, fields,
                f"tax matches PPN {rule.rate}% on {rule.base_ratio} of net",
            )  # fmt: skip
    return Check(
        "tax_rate", Status.FAIL, fields,
        f"tax {inv.tax.amount} (rate {inv.tax.rate}, base {inv.tax.base}) matches no PPN rule "
        f"for {inv.invoice_date}",
    )  # fmt: skip


def check_dates(inv: Invoice, rules: TaxRules, today: date | None = None) -> Check:
    fields = ("invoice_date", "due_date")
    if inv.invoice_date is None:
        return Check("dates", Status.SKIPPED, fields, "invoice date missing")
    if today is not None and (inv.invoice_date - today).days > 1:
        return Check("dates", Status.FAIL, fields, "invoice date is in the future")
    if inv.due_date is not None and inv.due_date < inv.invoice_date:
        return Check("dates", Status.FAIL, fields, "due date is before the invoice date")
    return Check("dates", Status.PASS, fields, "dates are consistent")


def check_npwp(inv: Invoice, rules: TaxRules) -> Check:
    fields = ("vendor.npwp",)
    if inv.vendor.npwp is None:
        return Check("npwp_format", Status.SKIPPED, fields, "no NPWP on the document")
    if normalize_npwp(inv.vendor.npwp) == inv.vendor.npwp:
        return Check("npwp_format", Status.PASS, fields, "NPWP has 15 or 16 digits")
    return Check("npwp_format", Status.FAIL, fields, "NPWP is not 15 or 16 digits")


def check_currency(inv: Invoice, rules: TaxRules) -> Check:
    fields = ("currency",)
    if inv.currency is None:
        return Check("currency_known", Status.SKIPPED, fields, "currency missing")
    if inv.currency in KNOWN_CURRENCIES:
        return Check("currency_known", Status.PASS, fields, f"{inv.currency} is a known currency")
    return Check("currency_known", Status.FAIL, fields, f"unknown currency {inv.currency!r}")


def validate(inv: Invoice, rules: TaxRules, today: date | None = None) -> list[Check]:
    return [
        check_line_items_sum(inv, rules),
        check_line_item_math(inv, rules),
        check_total(inv, rules),
        check_tax(inv, rules),
        check_dates(inv, rules, today),
        check_npwp(inv, rules),
        check_currency(inv, rules),
    ]


def failures(checks: list[Check]) -> list[Check]:
    return [c for c in checks if c.status is Status.FAIL]
