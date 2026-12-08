"""Independent evidence for a field value: page text, QR code, vendor master list.

Each check answers one narrow question and never edits a value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from scriba.domain.equality import values_equal
from scriba.domain.normalize import normalize_npwp, normalize_text, parse_amount, parse_date

# ---------------------------------------------------------------- page text

_NUMBER = re.compile(r"\d[\d.,]*\d|\d")
_DIGITS = re.compile(r"\d[\d.\-]*\d")
_DATE_PATTERNS = (
    re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b"),
    re.compile(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\b"),
    re.compile(r"\b\d{1,2}[ \-][A-Za-z]{3,10}\.?[ \-]\d{2,4}\b"),
    re.compile(r"\b[A-Za-z]{3,10}\.? \d{1,2},? \d{4}\b"),
)


def _norm(text: str | None) -> str:
    return (normalize_text(text) or "").casefold()


_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_CURRENCY_WORDS = {
    "IDR": ("rp", "idr", "rupiah"),
    "USD": ("usd", "us$", "$"),
    "SGD": ("sgd", "s$"),
    "EUR": ("eur", "€"),
}


@dataclass(frozen=True)
class PageEvidence:
    """Everything the text checks need, computed once per document."""

    text: str  # normalised (casefolded, single spaces)
    amounts: frozenset[Decimal]
    dates: frozenset[date]
    digit_runs: frozenset[str]
    percents: frozenset[Decimal]

    @classmethod
    def from_text(cls, raw: str) -> PageEvidence:
        amounts = {abs(a) for t in _NUMBER.findall(raw) if (a := parse_amount(t)) is not None}
        dates = {d for rx in _DATE_PATTERNS for t in rx.findall(raw) if (d := parse_date(t))}
        runs = {re.sub(r"\D", "", t) for t in _DIGITS.findall(raw)}
        pct = {a for t in _PERCENT.findall(raw) if (a := parse_amount(t)) is not None}
        return cls(_norm(raw), frozenset(amounts), frozenset(dates),
                   frozenset(runs), frozenset(pct))  # fmt: skip


def in_text(field: str, value: object, page: PageEvidence) -> bool:
    """True when `value` for `field` can be found in the page text."""
    if value is None:
        return False
    if field == "tax.rate" and isinstance(value, Decimal):
        return value in page.percents
    if isinstance(value, Decimal):
        return abs(value) in page.amounts
    if isinstance(value, date):
        return value in page.dates
    if not isinstance(value, str) or not value.strip():
        return False
    if field == "currency":
        return any(w in page.text for w in _CURRENCY_WORDS.get(value, (value.casefold(),)))
    if field in ("vendor.npwp", "payment.account_number"):
        digits = re.sub(r"\D", "", value)
        if digits in page.digit_runs:
            return True
        # long numbers printed with spaces ("123 456 7890") split into runs
        return len(digits) >= 10 and digits in re.sub(r"\D", "", page.text)
    return _norm(value) in page.text


# ---------------------------------------------------------------- QR code

QR_PREFIX = "SCRIBA-QR-1"
_QR_FIELDS = ("invoice_number", "invoice_date", "vendor.npwp", "total")


def parse_qr(payload: str) -> dict[str, object]:
    """Field values a QR code states. Only the known synthetic format is understood;
    any other payload states nothing (e-Faktur QR codes link to a tax office page
    and would need a lookup, which v1 does not do)."""
    parts = payload.split("|")
    if len(parts) != len(_QR_FIELDS) + 1 or parts[0] != QR_PREFIX:
        return {}
    out: dict[str, object] = {}
    for field, raw in zip(_QR_FIELDS, parts[1:], strict=True):
        if not raw:
            continue
        if field == "invoice_date":
            try:
                out[field] = date.fromisoformat(raw)
            except ValueError:
                continue
        elif field == "total":
            amount = parse_amount(raw)
            if amount is not None:
                out[field] = amount
        elif field == "vendor.npwp":
            npwp = normalize_npwp(raw)
            if npwp is not None:
                out[field] = npwp
        else:
            out[field] = raw
    return out


# ---------------------------------------------------------------- vendor master


@dataclass(frozen=True)
class VendorEntry:
    name: str
    npwp: str | None
    bank_name: str | None
    account_number: str | None


class VendorMaster:
    """The company's list of known vendors, looked up by NPWP or by exact name."""

    def __init__(self, entries: list[VendorEntry]) -> None:
        self.entries = entries
        self._by_npwp = {e.npwp: e for e in entries if e.npwp}
        self._by_name = {_norm(e.name): e for e in entries}

    def by_npwp(self, npwp: str | None) -> VendorEntry | None:
        return self._by_npwp.get(normalize_npwp(npwp) or npwp) if npwp else None

    def by_name(self, name: str | None) -> VendorEntry | None:
        return self._by_name.get(_norm(name)) if name else None

    def evidence_for(self, field: str, name: str | None, npwp: str | None) -> VendorEntry | None:
        """The entry that may confirm `field`, found WITHOUT using that field itself,
        so a value never confirms itself."""
        if field == "vendor.npwp":
            return self.by_name(name)
        if field == "vendor.name":
            return self.by_npwp(npwp)
        return self.by_npwp(npwp) or self.by_name(name)


_VENDOR_FIELDS = {
    "vendor.name": "name",
    "vendor.npwp": "npwp",
    "payment.bank_name": "bank_name",
    "payment.account_number": "account_number",
}


class External(StrEnum):
    CONFIRMS = "confirms"
    CONTRADICTS = "contradicts"
    NONE = "none"  # no outside source states this field


def external(
    field: str, value: object, qr: dict[str, object], vendor: VendorEntry | None
) -> External:
    """Compare with QR and vendor master. Any contradiction wins over a confirmation."""
    stated: list[object] = []
    if field in qr:
        stated.append(qr[field])
    if vendor is not None and field in _VENDOR_FIELDS:
        v = getattr(vendor, _VENDOR_FIELDS[field])
        if v is not None:
            stated.append(v)
    if not stated:
        return External.NONE
    if any(not values_equal(value, s) for s in stated):
        return External.CONTRADICTS
    return External.CONFIRMS
