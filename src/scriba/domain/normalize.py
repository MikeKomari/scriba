"""Normalisers for Indonesian and English invoice formats.

All functions are pure and return `None` when the input cannot be read with
certainty. They never guess.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

_CURRENCY_TOKENS = re.compile(r"(?i)\b(?:rp|idr|usd|us\$|sgd|eur)\b\.?|rp\.?|\$|€")
_AMOUNT_CHARS = re.compile(r"[^0-9.,\-()]")

_ID_MONTHS = {
    "januari": 1, "jan": 1,
    "februari": 2, "feb": 2, "pebruari": 2,
    "maret": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5,
    "juni": 6, "jun": 6,
    "juli": 7, "jul": 7,
    "agustus": 8, "agu": 8, "agt": 8, "ags": 8, "agust": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10,
    "november": 11, "nov": 11, "nopember": 11, "nop": 11,
    "desember": 12, "des": 12,
}  # fmt: skip
_EN_MONTHS = {
    "january": 1, "february": 2, "march": 3, "may": 5, "june": 6, "july": 7,
    "august": 8, "aug": 8, "october": 10, "oct": 10, "december": 12, "dec": 12,
}  # fmt: skip
MONTHS: dict[str, int] = {**_ID_MONTHS, **_EN_MONTHS}

_CURRENCIES = {
    "rp": "IDR", "rp.": "IDR", "idr": "IDR", "rupiah": "IDR",
    "usd": "USD", "us$": "USD", "$": "USD",
    "sgd": "SGD", "s$": "SGD",
    "eur": "EUR", "€": "EUR",
}  # fmt: skip
KNOWN_CURRENCIES: frozenset[str] = frozenset(_CURRENCIES.values())


def parse_amount(text: str | None) -> Decimal | None:
    """Parse an amount written in Indonesian or English style.

    `Rp 1.234.567,00`, `1,234,567.00`, `Rp1.234.567,-`, `IDR 1 234 567` and
    `(1.000)` (negative) are all understood. A single separator followed by
    exactly three digits is a thousands separator (`1.234` = 1234), because
    rupiah amounts almost never carry three decimals.
    """
    if text is None:
        return None
    s = text.strip()
    if not s:
        return None
    s = re.sub(r",\s*-+$|\.\s*-+$", "", s)  # "1.000,-" means no cents
    s = _CURRENCY_TOKENS.sub("", s)
    s = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}\b)", "", s)  # "1 234 567"
    s = _AMOUNT_CHARS.sub("", s)
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    if s.startswith("-"):
        negative, s = True, s[1:]
    if not s or not re.fullmatch(r"[0-9][0-9.,]*", s):
        return None

    dots, commas = s.count("."), s.count(",")
    if dots and commas:
        decimal_sep = "." if s.rfind(".") > s.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        if s.count(decimal_sep) > 1:
            return None
        integer, _, frac = s.partition(decimal_sep)
        if not _valid_grouping(integer, thousands_sep):
            return None
        s = integer.replace(thousands_sep, "") + "." + frac
    elif dots or commas:
        sep = "." if dots else ","
        parts = s.split(sep)
        if len(parts) > 2 or len(parts[-1]) == 3:
            if not _valid_grouping(s, sep):
                return None
            s = s.replace(sep, "")
        else:
            s = parts[0] + "." + parts[1]
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def _valid_grouping(text: str, sep: str) -> bool:
    groups = text.split(sep)
    if len(groups) == 1:
        return True
    return 1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])


def parse_date(text: str | None) -> date | None:
    """Parse a date. Numeric dates are day-first (Indonesian convention).

    Understood: `31/12/2026`, `31-12-2026`, `31.12.26`, `2026-12-31`,
    `12 Januari 2026`, `12 Jan 2026`, `January 12, 2026`.
    """
    if text is None:
        return None
    s = text.strip().lower().replace(",", " ")
    s = re.sub(r"\s+", " ", s)

    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return _mk(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2}|\d{4})", s)
    if m:
        return _mk(_year(m[3]), int(m[2]), int(m[1]))
    m = re.fullmatch(r"(\d{1,2})[ \-]([a-z]+)\.?[ \-](\d{2}|\d{4})", s)
    if m and m[2] in MONTHS:
        return _mk(_year(m[3]), MONTHS[m[2]], int(m[1]))
    m = re.fullmatch(r"([a-z]+)\.? (\d{1,2}) (\d{4})", s)
    if m and m[1] in MONTHS:
        return _mk(int(m[3]), MONTHS[m[1]], int(m[2]))
    return None


def _year(text: str) -> int:
    y = int(text)
    return 2000 + y if y < 100 else y


def _mk(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def normalize_currency(text: str | None) -> str | None:
    """Map a currency word or symbol to its ISO 4217 code, or `None` if unknown."""
    if text is None:
        return None
    s = text.strip().lower()
    if s.upper() in KNOWN_CURRENCIES:
        return s.upper()
    return _CURRENCIES.get(s)


def normalize_npwp(text: str | None) -> str | None:
    """Return the NPWP as digits only, or `None` if it is not 15 or 16 digits.

    15 digits is the old format (`99.999.999.9-999.999`); 16 digits is the
    format under PMK 112/PMK.03/2022 (NIK for residents, or a leading 0 added
    to the old number). See docs/data.md.
    """
    if text is None:
        return None
    digits = re.sub(r"[\s.\-]", "", text)
    if not re.fullmatch(r"\d{15}|\d{16}", digits):
        return None
    return digits


def format_npwp(digits: str) -> str:
    """Format 15 digits as `99.999.999.9-999.999`; 16 digits stay plain."""
    if len(digits) == 15:
        d = digits
        return f"{d[0:2]}.{d[2:5]}.{d[5:8]}.{d[8]}-{d[9:12]}.{d[12:15]}"
    return digits


def parse_percent(text: str | None) -> Decimal | None:
    """`"11%"`, `"PPN 12 %"`, `"12,5%"` -> Decimal percent."""
    if text is None:
        return None
    m = re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", text)
    if not m:
        return None
    return Decimal(m[1].replace(",", "."))


def normalize_text(text: str | None) -> str | None:
    """Collapse whitespace; `None` for empty."""
    if text is None:
        return None
    s = re.sub(r"\s+", " ", text).strip()
    return s or None
