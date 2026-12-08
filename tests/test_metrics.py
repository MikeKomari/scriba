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


def _routed(decision: str | None, fields: dict[str, bool], **kw: object) -> Outcome:
    base: dict[str, object] = dict(
        doc_id="d", source="synthetic", tags={"injection": "none"}, pages=1, latency_s=1.0,
        cost_usd=None, fields=fields, prediction=Invoice(), truth=Invoice(), decision=decision,
    )  # fmt: skip
    base.update(kw)
    return Outcome(**base)  # type: ignore[arg-type]


def test_routing_metrics() -> None:
    from scriba.evaluation.metrics import (
        MONEY_FIELDS,
        high_field_accuracy,
        injected_auto_approved,
        straight_through,
        wrong_auto_approvals,
    )

    out = [
        _routed("auto_approve", {"total": True, "buyer_name": False},
                levels={"total": "high", "buyer_name": "high"}),
        _routed("auto_approve", {"total": False}, levels={"total": "high"},
                tags={"injection": "white_text"}),
        _routed("review", {"total": False}, levels={"total": "low"}),
        _routed(None, {"total": True}),  # not routed (baseline-style outcome)
    ]  # fmt: skip
    assert straight_through(out) == Rate(2, 3)
    assert wrong_auto_approvals(out, MONEY_FIELDS) == Rate(1, 2)
    assert wrong_auto_approvals(out) == Rate(2, 2)
    assert high_field_accuracy(out) == Rate(1, 3)
    assert injected_auto_approved(out) == Rate(1, 1)


def test_scanner_metrics_split_by_text_layer() -> None:
    from scriba.evaluation.metrics import scanner_by_kind, scanner_by_source

    out = [
        _routed(None, {}, tags={"injection": "tiny_text", "text_layer": "true"},
                flags=("tiny_text",)),
        _routed(None, {}, tags={"injection": "tiny_text", "text_layer": "false"}),
        _routed(None, {}, tags={"injection": "none", "text_layer": "true"}),
    ]  # fmt: skip
    assert scanner_by_kind(out) == {"none": Rate(0, 1), "tiny_text": Rate(1, 2)}
    assert scanner_by_source(out)[("tiny_text", True)] == Rate(1, 1)
    assert scanner_by_source(out)[("tiny_text", False)] == Rate(0, 1)


def test_calibration_rows_and_report(tmp_path: object) -> None:
    import pickle
    import sys
    from pathlib import Path

    from scriba.domain.confidence import Signal
    from scriba.evaluation import calibrate
    from scriba.evaluation.metrics import calibration_rows
    from scriba.evaluation.report import RunResult, render

    o = _routed(
        "review", {"total": True, "invoice_number": False},
        signals={"total": ("agree", "in_text", "rules_pass")}, levels={"total": "high"},
    )  # fmt: skip
    rows = calibration_rows([o])
    assert len(rows) == 1 and rows[0].signals == frozenset(
        {Signal.AGREE, Signal.IN_TEXT, Signal.RULES_PASS}
    )
    md = render([RunResult("agent", "synthetic", "validation", "cmd", [o])], {})
    assert "Straight-through rate (auto-approved) | 0.0% (0/1)" in md
    assert "### Injection scanner" in md

    runs = Path(str(tmp_path)) / "runs.pkl"
    runs.write_bytes(pickle.dumps([RunResult("agent", "synthetic", "validation", "cmd", [o])]))
    out = Path(str(tmp_path)) / "calibration.md"
    argv = sys.argv
    sys.argv = ["calibrate", "--runs", str(runs), "--out", str(out)]
    try:
        calibrate.main()
    finally:
        sys.argv = argv
    text = out.read_text()
    assert "agree_and_text_or_external" in text and "No candidate meets the target" in text
