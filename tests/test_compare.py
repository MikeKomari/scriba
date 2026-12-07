from datetime import date
from decimal import Decimal

from scriba.domain.schema import Invoice, LineItem
from scriba.evaluation.compare import compare, values_equal


def test_values_equal_rules() -> None:
    assert values_equal(None, None)
    assert not values_equal(None, Decimal(1))
    assert values_equal(Decimal("1000"), Decimal("1000.00"))
    assert values_equal("PT  Maju Jaya.", "pt maju jaya")
    assert values_equal(date(2026, 1, 1), date(2026, 1, 1))
    assert not values_equal(Decimal(0), Decimal(1))


def test_compare_line_items_needs_same_count_and_amounts() -> None:
    li = LineItem(description="a", quantity=Decimal(1), unit_price=Decimal(5), amount=Decimal(5))
    truth = Invoice(line_items=[li], total=Decimal(5))
    assert compare(Invoice(line_items=[li], total=Decimal(5)), truth, ("line_items", "total")) == {
        "line_items": True,
        "total": True,
    }
    assert compare(Invoice(line_items=[]), truth, ("line_items",)) == {"line_items": False}
