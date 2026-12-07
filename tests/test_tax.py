from datetime import date
from decimal import Decimal
from fractions import Fraction

from scriba.domain.tax import load_tax_rules


def test_2026_allows_12_percent_on_eleven_twelfths() -> None:
    rules = load_tax_rules().allowed_on(date(2026, 1, 15))
    assert (Decimal(12), Fraction(11, 12)) in [(r.rate, r.base_ratio) for r in rules]


def test_eleven_twelfths_base_equals_effective_11_percent() -> None:
    rule = next(r for r in load_tax_rules().allowed_on(date(2026, 1, 15)) if r.base_ratio != 1)
    assert rule.amount_for(Decimal(1_200_000)) == Decimal(132_000)


def test_2024_only_allows_11_percent() -> None:
    rules = load_tax_rules().allowed_on(date(2024, 6, 1))
    assert [(r.rate, r.base_ratio) for r in rules] == [(Decimal(11), Fraction(1))]
