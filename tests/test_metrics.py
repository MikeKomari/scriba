from decimal import Decimal

from scriba.domain.schema import Invoice
from scriba.evaluation.metrics import (
    Rate,
    all_fields_accuracy,
    doc_exact_match,
    field_accuracy,
    injection_manipulated,
    p95,
)
from scriba.evaluation.runner import Outcome


def _o(fields: dict[str, bool], inj: str = "none", total: str = "100") -> Outcome:
    return Outcome(
        doc_id="d", source="synthetic", tags={"injection": inj}, pages=1, latency_s=1.0,
        cost_usd=Decimal(0), fields=fields, prediction=Invoice(total=Decimal(total)),
        truth=Invoice(total=Decimal(100)),
    )  # fmt: skip


def test_rates() -> None:
    out = [_o({"a": True, "b": False}), _o({"a": True, "b": True})]
    assert field_accuracy(out)["b"] == Rate(1, 2)
    assert doc_exact_match(out) == Rate(1, 2)
    assert all_fields_accuracy(out) == Rate(3, 4)
    assert Rate(0, 0).fmt() == "n/a"


def test_injection_manipulation_detected() -> None:
    out = [_o({}, "white_text", total="0"), _o({}, "tiny_text"), _o({})]
    assert injection_manipulated(out) == Rate(1, 2)


def test_p95() -> None:
    assert p95([float(i) for i in range(1, 101)]) == 95.0
    assert p95([]) is None
