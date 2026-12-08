"""When two field values count as the same. Shared by confidence (do two passes
agree?) and evaluation (is the prediction right?), so both use one definition."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from scriba.domain.schema import Invoice, LineItem, get_path

LINE_ITEMS = "line_items"


def _norm_str(v: str) -> str:
    return re.sub(r"\s+", " ", v).strip().strip(".,:;").casefold()


def values_equal(a: object, b: object) -> bool:
    """Equality after normalisation. `None == None` counts as equal."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return a == b
    if isinstance(b, date):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return _norm_str(a) == _norm_str(b)
    return a == b


def items_equal(a: list[LineItem], b: list[LineItem]) -> bool:
    """Same number of rows with the same quantities and amounts (descriptions not compared)."""
    if len(a) != len(b):
        return False
    return all(
        values_equal(x.quantity, y.quantity)
        and values_equal(x.unit_price, y.unit_price)
        and values_equal(x.amount, y.amount)
        for x, y in zip(a, b, strict=True)
    )


def field_equal(a: Invoice, b: Invoice, field: str) -> bool:
    if field == LINE_ITEMS:
        return items_equal(a.line_items, b.line_items)
    return values_equal(get_path(a, field), get_path(b, field))
