"""Field-by-field comparison of a prediction with the ground truth."""

from __future__ import annotations

from scriba.domain.equality import LINE_ITEMS, field_equal, values_equal
from scriba.domain.schema import Invoice

__all__ = ["LINE_ITEMS", "compare", "values_equal"]


def compare(pred: Invoice, truth: Invoice, fields: tuple[str, ...]) -> dict[str, bool]:
    return {f: field_equal(pred, truth, f) for f in fields}
