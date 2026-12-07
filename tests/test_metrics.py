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


def _checked(checks: dict[str, str], total_ok: bool) -> Outcome:
    return Outcome(
        doc_id="d", source="synthetic", tags={}, pages=1, latency_s=1.0, cost_usd=None,
        fields={"total": total_ok, "subtotal": True}, prediction=Invoice(), truth=Invoice(),
        checks=checks,
    )  # fmt: skip


def test_valid_but_wrong_counts_only_documents_that_passed_all_checks() -> None:
    from scriba.evaluation.metrics import all_checks_pass, mean_cost, valid_but_wrong

    ok = {"total_math": "pass", "tax_rate": "pass", "npwp_format": "skipped"}
    out = [
        _checked(ok, total_ok=True),
        _checked(ok, total_ok=False),  # passed every check, yet the total is wrong
        _checked({"total_math": "fail", "tax_rate": "pass"}, total_ok=False),
    ]
    assert all_checks_pass(out) == Rate(2, 3)
    assert valid_but_wrong(out) == Rate(1, 2)
    assert mean_cost(out) is None
