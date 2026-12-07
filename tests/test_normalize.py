from datetime import date
from decimal import Decimal

import pytest

from scriba.domain.normalize import (
    format_npwp,
    normalize_currency,
    normalize_npwp,
    parse_amount,
    parse_date,
    parse_percent,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rp 1.234.567,00", "1234567.00"),
        ("Rp1.234.567,-", "1234567"),
        ("1,234,567.00", "1234567.00"),
        ("IDR 1,234,567", "1234567"),
        ("1.234.567", "1234567"),
        ("1.234", "1234"),
        ("1,234", "1234"),
        ("12,5", "12.5"),
        ("1234.56", "1234.56"),
        ("IDR 1 234 567", "1234567"),
        ("(1.000)", "-1000"),
        ("-50.000", "-50000"),
        ("0", "0"),
        ("Rp. 25.000", "25000"),
        ("USD 1,250.50", "1250.50"),
    ],
)
def test_parse_amount(text: str, expected: str) -> None:
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize(
    "text", [None, "", "abc", "1.23.4", "12.34.567", "1,2,3", "Rp", "1.234,5,6"]
)
def test_parse_amount_rejects_ambiguous(text: str | None) -> None:
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12/01/2026", date(2026, 1, 12)),
        ("12-01-2026", date(2026, 1, 12)),
        ("12.01.26", date(2026, 1, 12)),
        ("2026-01-12", date(2026, 1, 12)),
        ("12 Januari 2026", date(2026, 1, 12)),
        ("1 Agustus 2025", date(2025, 8, 1)),
        ("17 Agt 2025", date(2025, 8, 17)),
        ("5 Okt 2025", date(2025, 10, 5)),
        ("31 Desember 2025", date(2025, 12, 31)),
        ("3 Mei 2026", date(2026, 5, 3)),
        ("12 Jan 2026", date(2026, 1, 12)),
        ("January 12, 2026", date(2026, 1, 12)),
        ("12 March 2026", date(2026, 3, 12)),
        ("12-Nop-2025", date(2025, 11, 12)),
    ],
)
def test_parse_date(text: str, expected: date) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    "text", [None, "", "31/02/2026", "13 Smarch 2026", "2026/13/01", "tomorrow"]
)
def test_parse_date_rejects_invalid(text: str | None) -> None:
    assert parse_date(text) is None


def test_numeric_dates_are_day_first() -> None:
    assert parse_date("03/04/2026") == date(2026, 4, 3)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rp", "IDR"),
        ("IDR", "IDR"),
        ("rupiah", "IDR"),
        ("US$", "USD"),
        ("usd", "USD"),
        ("SGD", "SGD"),
        ("€", "EUR"),
        ("XYZ", None),
        (None, None),
    ],
)
def test_normalize_currency(text: str | None, expected: str | None) -> None:
    assert normalize_currency(text) == expected


def test_npwp_formats() -> None:
    assert normalize_npwp("01.234.567.8-901.234") == "012345678901234"
    assert normalize_npwp("0012345678901234") == "0012345678901234"
    assert normalize_npwp("1234") is None
    assert normalize_npwp("01.234.567.8-901.23X") is None
    assert format_npwp("012345678901234") == "01.234.567.8-901.234"


def test_parse_percent() -> None:
    assert parse_percent("PPN 11%") == Decimal("11")
    assert parse_percent("VAT 12 %") == Decimal("12")
    assert parse_percent("12,5%") == Decimal("12.5")
    assert parse_percent("no rate") is None
