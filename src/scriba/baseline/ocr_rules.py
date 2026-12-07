"""Approach 1: OCR + rules baseline.

Text comes from the PDF text layer or Tesseract; fields come from regular
expressions keyed on Indonesian and English labels. No model, no validation,
no confidence. It exists so the vision model and the agent have to beat it.
"""

from __future__ import annotations

import re
from decimal import Decimal

from scriba.domain.normalize import (
    normalize_npwp,
    normalize_text,
    parse_amount,
    parse_date,
    parse_percent,
)
from scriba.domain.schema import Invoice, LineItem, NullReason, Payment, Tax, Vendor

_AMOUNT = re.compile(r"\(?-?(?:Rp\.?\s?|IDR\s|USD\s)?-?\d[\d.,]*(?:,-)?\)?", re.IGNORECASE)
_NPWP = re.compile(r"\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}|\b\d{15,16}\b")

_LABELS: dict[str, re.Pattern[str]] = {
    "subtotal": re.compile(r"^\s*(sub\s*-?\s*total|jumlah\s+harga)\b", re.I),
    "discount": re.compile(r"^\s*(diskon|discount|disc\b|potongan)", re.I),
    "dpp": re.compile(r"^\s*(dpp|tax\s+base)", re.I),
    "tax": re.compile(r"^\s*(ppn|vat|tax\b|pajak|pb1)", re.I),
    "other": re.compile(r"^\s*(bea\s+meterai|stamp\s+duty|service|svc)", re.I),
    "total": re.compile(r"^\s*(grand\s+)?total\b(?!\s*(qty|item))", re.I),
}


def _after_colon(line: str) -> str:
    return line.rsplit(":", 1)[1].strip() if ":" in line else ""


def _last_amount(line: str) -> Decimal | None:
    tokens = _AMOUNT.findall(line)
    for tok in reversed(tokens):
        v = parse_amount(tok)
        if v is not None:
            return v
    return None


def _line_item(line: str) -> LineItem | None:
    s = re.sub(r"(?i)\b(rp\.?|idr|usd)\s?", "", line).strip()
    m = re.match(
        r"^(?P<desc>.*?\D)\s+(?P<qty>\d{1,4})\s+(?P<unit>[\d.,]+(?:,-)?)\s+(?P<amt>[\d.,]+(?:,-)?)$",
        s,
    )
    if not m:
        return None
    unit, amt = parse_amount(m["unit"]), parse_amount(m["amt"])
    if unit is None or amt is None:
        return None
    return LineItem(
        description=normalize_text(m["desc"]),
        quantity=Decimal(m["qty"]),
        unit_price=unit,
        amount=amt,
    )


def extract(text: str) -> Invoice:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    low = [ln.lower() for ln in lines]
    reasons: dict[str, NullReason] = {}

    def field(pattern: str, exclude: str | None = None) -> str | None:
        rx = re.compile(pattern, re.I)
        ex = re.compile(exclude, re.I) if exclude else None
        for ln in lines:
            if rx.search(ln) and not (ex and ex.search(ln)):
                v = _after_colon(ln)
                if v:
                    return v
        return None

    number = field(r"(no\.?\s*faktur|invoice\s*no|no\.?\s*invoice|nomor)")
    inv_date = parse_date(field(r"\b(tanggal|date)\b", exclude=r"(jatuh|due)"))
    due = parse_date(field(r"(jatuh\s*tempo|due\s*date)"))

    npwp = None
    for ln in lines:
        if "npwp" in ln.lower():
            m = _NPWP.search(ln)
            npwp = normalize_npwp(m[0]) if m else None
            break

    vendor_name = lines[0] if lines else None
    address = lines[1] if len(lines) > 1 and re.match(r"(?i)jl\.?\s", lines[1]) else None

    buyer = None
    for i, ln in enumerate(low):
        if re.search(r"(kepada|bill\s*to)", ln):
            after = _after_colon(lines[i])
            buyer = after or (lines[i + 1] if i + 1 < len(lines) else None)
            break

    currency = "USD" if any("usd" in ln for ln in low) else "IDR"

    found: dict[str, Decimal | None] = dict.fromkeys(_LABELS)
    tax_rate: Decimal | None = None
    for ln in lines:
        for key, rx in _LABELS.items():
            if found[key] is None and rx.search(ln):
                if key == "total" and re.search(r"(?i)sub\s*-?\s*total", ln):
                    continue
                found[key] = _last_amount(ln)
                if key == "tax":
                    tax_rate = parse_percent(ln)
                break

    items = [it for it in (_line_item(ln) for ln in lines) if it is not None]

    bank = field(r"^\s*bank\b")
    account_raw = field(r"(no\.?\s*rekening|account\s*no)")
    account = re.sub(r"\D", "", account_raw) if account_raw else None

    discount = found["discount"]
    values: dict[str, object] = {
        "vendor.npwp": npwp, "vendor.address": address, "buyer_name": buyer,
        "invoice_number": number, "invoice_date": inv_date, "due_date": due,
        "subtotal": found["subtotal"], "discount": discount, "tax.base": found["dpp"],
        "tax.amount": found["tax"], "other_charges": found["other"], "total": found["total"],
        "payment.bank_name": bank, "payment.account_number": account or None,
    }  # fmt: skip
    for k, v in values.items():
        if v is None:
            reasons[k] = NullReason.NOT_PRESENT

    return Invoice(
        vendor=Vendor(name=vendor_name, npwp=npwp, address=address),
        buyer_name=buyer,
        invoice_number=number.split()[0] if number else None,
        invoice_date=inv_date,
        due_date=due,
        currency=currency,
        line_items=items,
        subtotal=found["subtotal"],
        discount=abs(discount) if discount is not None else None,
        tax=Tax(rate=tax_rate, base=found["dpp"], amount=found["tax"]),
        other_charges=found["other"],
        total=found["total"],
        payment=Payment(bank_name=bank, account_number=account or None),
        null_reasons=dict(sorted(reasons.items())),
    )
