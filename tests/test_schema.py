from decimal import Decimal

import pytest
from pydantic import ValidationError

from scriba.domain.schema import Invoice, NullReason, get_path, json_schema


def test_round_trip_keeps_decimals_exact() -> None:
    inv = Invoice(subtotal=Decimal("1234567.89"), null_reasons={"due_date": NullReason.NOT_PRESENT})
    again = Invoice.model_validate_json(inv.model_dump_json())
    assert again == inv
    assert again.subtotal == Decimal("1234567.89")


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Invoice.model_validate({"approve": True})


def test_get_path() -> None:
    inv = Invoice.model_validate({"tax": {"amount": "11000"}})
    assert get_path(inv, "tax.amount") == Decimal("11000")


def test_json_schema_has_version() -> None:
    assert "schema_version" in json_schema()["properties"]  # type: ignore[operator]
