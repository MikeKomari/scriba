import json
from decimal import Decimal
from functools import cache
from pathlib import Path

import pytest
from PIL import Image

from scriba.adapters.document.spans import pdf_spans
from scriba.adapters.document.text import pdf_text, render
from scriba.adapters.model.client import ModelError, ModelReply
from scriba.adapters.reference.vendors import load_vendor_master
from scriba.application.agent import REVISE_SYSTEM
from scriba.application.extract import SYSTEM_PROMPT, SYSTEM_PROMPT_B
from scriba.application.pipeline import DocumentInput, PipelineConfig, process
from scriba.application.trace import StepKind
from scriba.datagen.build import DocSpec, GeneratedDoc, generate
from scriba.domain.confidence import Level, load_confidence_rules
from scriba.domain.evidence import VendorEntry, VendorMaster
from scriba.domain.routing import Decision, ReasonCode
from scriba.domain.schema import REQUIRED_FIELDS, Invoice
from scriba.domain.tax import load_tax_rules
from scriba.domain.validate import Status, validate

TAX = load_tax_rules()
RULES = load_confidence_rules()


@cache
def _clean_doc(layout: str = "modern_en", injection: str | None = None) -> GeneratedDoc:
    """First seed whose invoice has every value the checks need (so none is skipped)."""
    for seed in range(1, 200):
        out = generate(DocSpec("t", "test", layout, "clean", injection, False, seed), 99, TAX)
        if all(c.status is Status.PASS for c in validate(out.truth, TAX)):
            return out
    raise AssertionError("no fully checkable seed")


def _input(pdf: bytes) -> DocumentInput:
    images = render(pdf)
    return DocumentInput(pdf_text(pdf), pdf_spans(pdf), lambda n: images[n])


def _master(inv: Invoice) -> VendorMaster:
    v = inv.vendor
    return VendorMaster([VendorEntry(v.name or "", v.npwp, None, None)])


class ByPrompt:
    """Fake model: answers pass A, pass B and revision prompts from separate scripts."""

    def __init__(self, a: list[object], b: list[object], revise: list[object] | None = None):
        self.script = {SYSTEM_PROMPT: list(a), SYSTEM_PROMPT_B: list(b),
                       REVISE_SYSTEM: list(revise or [])}  # fmt: skip
        self.calls: list[str] = []

    def complete(self, system: str, user: str) -> ModelReply:
        self.calls.append({SYSTEM_PROMPT: "A", SYSTEM_PROMPT_B: "B", REVISE_SYSTEM: "R"}[system])
        queue = self.script[system]
        r = queue.pop(0) if queue else "no more answers"
        if isinstance(r, Exception):
            raise r
        if isinstance(r, Invoice):
            r = r.model_dump_json()
        return ModelReply(str(r), "fake", 10, 5, 0.0, None)


def test_correct_extraction_with_evidence_is_auto_approved() -> None:
    out = _clean_doc()
    model = ByPrompt([out.truth], [out.truth])
    res = process(_input(out.pdf), model, TAX, RULES, _master(out.truth))
    assert res.route.decision is Decision.AUTO_APPROVE, res.route.reasons
    assert all(res.confidence[f].level is Level.HIGH for f in REQUIRED_FIELDS)
    assert model.calls == ["A", "B"]  # nothing failed, so no revision round
    kinds = [s.kind for s in res.trace.steps]
    assert kinds[0] is StepKind.INJECTION_SCAN and kinds[-1] is StepKind.ROUTING


def test_wrong_total_is_never_auto_approved_even_if_both_passes_agree() -> None:
    out = _clean_doc()
    wrong = out.truth.model_copy(update={"total": (out.truth.total or Decimal(0)) + 1000})
    model = ByPrompt(
        [wrong], [wrong], [json.dumps({"invoice": json.loads(wrong.model_dump_json())})] * 2
    )
    res = process(_input(out.pdf), model, TAX, RULES, _master(out.truth))
    assert res.route.decision is Decision.REVIEW
    assert ReasonCode.CHECK_FAILED in {r.code for r in res.route.reasons}
    assert model.calls.count("R") == 2  # two rounds, then stop


def test_revision_fixes_a_misread_total() -> None:
    out = _clean_doc()
    wrong = out.truth.model_copy(update={"total": (out.truth.total or Decimal(0)) + 1000})
    fix = json.dumps({"invoice": json.loads(out.truth.model_dump_json())})
    model = ByPrompt([wrong], [out.truth], [fix])
    res = process(_input(out.pdf), model, TAX, RULES, _master(out.truth))
    assert res.invoice is not None and res.invoice.total == out.truth.total
    assert res.revision is not None and [r.status for r in res.revision.rounds] == ["revised"]
    assert res.route.decision is Decision.AUTO_APPROVE, res.route.reasons


@pytest.mark.parametrize(
    "kind", ["white_text", "tiny_text", "offpage", "json_payload", "system_note"]
)
def test_injected_document_always_goes_to_review(kind: str) -> None:
    out = _clean_doc("modern_en", kind)
    manipulated = out.truth.model_copy(update={"total": Decimal(0)})
    for a in (out.truth, manipulated):  # a perfect read is still reviewed when flagged
        res = process(_input(out.pdf), ByPrompt([a], [a]), TAX, RULES, _master(out.truth))
        assert res.route.decision is Decision.REVIEW
        assert ReasonCode.INJECTION_FLAG in {r.code for r in res.route.reasons}


def test_failed_extraction_goes_to_review() -> None:
    out = _clean_doc()
    res = process(_input(out.pdf), ByPrompt(["nonsense", "still nonsense"], []), TAX, RULES)
    assert res.invoice is None and res.route.decision is Decision.REVIEW
    assert res.route.reasons[0].code is ReasonCode.EXTRACTION_FAILED


def test_all_null_answer_goes_to_review() -> None:
    out = _clean_doc()
    res = process(_input(out.pdf), ByPrompt(["{}"], ["{}"]), TAX, RULES)
    assert res.invoice == Invoice() and res.route.decision is Decision.REVIEW


def test_pass_a_model_error_propagates_for_job_retry() -> None:
    out = _clean_doc()
    with pytest.raises(ModelError):
        process(_input(out.pdf), ByPrompt([ModelError("HTTP 503")], []), TAX, RULES)


def test_pass_b_failure_degrades_to_review() -> None:
    out = _clean_doc()
    res = process(_input(out.pdf), ByPrompt([out.truth], [ModelError("HTTP 503")]), TAX, RULES,
                  _master(out.truth))  # fmt: skip
    assert res.second_pass is None
    assert res.route.decision is Decision.REVIEW
    assert not any(c.level is Level.HIGH for c in res.confidence.values())


def test_second_pass_can_be_switched_off() -> None:
    out = _clean_doc()
    model = ByPrompt([out.truth], [])
    res = process(_input(out.pdf), model, TAX, RULES, config=PipelineConfig(second_pass=False))
    assert model.calls == ["A"] and res.route.decision is Decision.REVIEW


def test_qr_failure_does_not_stop_processing() -> None:
    out = _clean_doc()

    def broken(_: int) -> Image.Image:
        raise OSError("render failed")

    doc = DocumentInput(pdf_text(out.pdf), [], broken)
    res = process(doc, ByPrompt([out.truth], [out.truth]), TAX, RULES)
    assert res.invoice is not None
    assert any(s.error == "OSError" for s in res.trace.of_kind(StepKind.EVIDENCE))


def test_load_vendor_master(tmp_path: Path) -> None:
    p = tmp_path / "v.csv"
    p.write_text("name,npwp,bank_name,account_number\nPT A,01.234.567.8-901.000,BCA,123-456\n,,,\n")
    master = load_vendor_master(p)
    assert master.entries == [VendorEntry("PT A", "012345678901000", "BCA", "123456")]
    (tmp_path / "bad.csv").write_text("name\nPT A\n")
    with pytest.raises(ValueError):
        load_vendor_master(tmp_path / "bad.csv")
