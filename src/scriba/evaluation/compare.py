"""Field-by-field comparison of a prediction with the ground truth."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from scriba.domain.schema import Invoice, LineItem, get_path

LINE_ITEMS = "line_items"


def _norm_str(v: str) -> str:
    return re.sub(r"\s+", " ", v).strip().strip(".,:;").casefold()


def values_equal(pred: object, truth: object) -> bool:
    """Equality after normalisation. `None == None` counts as correct."""
    if pred is None or truth is None:
        return pred is None and truth is None
    if isinstance(truth, Decimal) and isinstance(pred, Decimal):
        return pred == truth
    if isinstance(truth, date):
        return pred == truth
    if isinstance(truth, str) and isinstance(pred, str):
        return _norm_str(pred) == _norm_str(truth)
    return pred == truth


def _items_equal(pred: list[LineItem], truth: list[LineItem]) -> bool:
    if len(pred) != len(truth):
        return False
    return all(
        values_equal(p.quantity, t.quantity)
        and values_equal(p.unit_price, t.unit_price)
        and values_equal(p.amount, t.amount)
        for p, t in zip(pred, truth, strict=True)
    )


def compare(pred: Invoice, truth: Invoice, fields: tuple[str, ...]) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for f in fields:
        if f == LINE_ITEMS:
            out[f] = _items_equal(pred.line_items, truth.line_items)
        else:
            out[f] = values_equal(get_path(pred, f), get_path(truth, f))
    return out
