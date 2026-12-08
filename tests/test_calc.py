from decimal import Decimal

import pytest

from scriba.domain.calc import CalcError, calc


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("1 + 2 * 3", "7"),
        ("(1 + 2) * 3", "9"),
        ("1000000 * 11 / 100", "110000"),
        ("1250000.50 - 0.50", "1250000"),
        ("-5 + 2", "-3"),
        ("--5", "5"),
        ("10 / 4", "2.5"),
        ("0.1 + 0.2", "0.3"),  # Decimal, not float
        ("1000000 * 11 / 12 * 12 / 100", "110000"),
    ],
)
def test_calc(expr: str, expected: str) -> None:
    assert calc(expr) == Decimal(expected)


@pytest.mark.parametrize(
    "expr",
    [
        "",
        "__import__('os')",
        "2 ** 10",
        "1e9",
        "1,000",
        "abs(1)",
        "1 / 0",
        "(1 + 2",
        "1 + 2)",
        "1 +",
        "(" * 30 + "1" + ")" * 30,
        "1+" * 150 + "1",
    ],
)
def test_calc_rejects(expr: str) -> None:
    with pytest.raises(CalcError):
        calc(expr)
