import random
from datetime import date
from decimal import Decimal

import pytest

from scriba.adapters.document.text import text_layer
from scriba.datagen.build import DocSpec, generate
from scriba.datagen.render import qr_payload
from scriba.domain.confidence import (
    CalibrationRow,
    Evidence,
    Level,
    LevelRule,
    Signal,
    calibrate,
    load_confidence_rules,
    score,
    signals_for,
    wilson_lower,
)
from scriba.domain.evidence import (
    External,
    PageEvidence,
    VendorEntry,
    VendorMaster,
    external,
    in_text,
    parse_qr,
)
from scriba.domain.injection import Flag, FlagKind
from scriba.domain.routing import Decision, ReasonCode, route
from scriba.domain.schema import REQUIRED_FIELDS, Invoice, LineItem, Tax, Vendor
from scriba.domain.tax import load_tax_rules
from scriba.domain.validate import Status, validate

TAX = load_tax_rules()
RULES = load_confidence_rules()
TEXT = """PT Sinar Jaya Abadi   NPWP: 01.234.567.8-901.000
Faktur No: INV/2026/0042   Tanggal: 12 Januari 2026   Jatuh tempo: 11/02/2026
Subtotal Rp 1.000.000,00   PPN 12% Rp 110.000,00   Total Rp 1.110.000,00
Bank BCA a.n. PT Sinar Jaya Abadi, rek. 123 456 7890"""
PAGE = PageEvidence.from_text(TEXT)


@pytest.mark.parametrize(
    ("field", "value", "found"),
    [
        ("total", Decimal("1110000"), True),
        ("total", Decimal("1110001"), False),
        ("subtotal", Decimal("1000000.00"), True),
        ("tax.rate", Decimal("12"), True),
        ("tax.rate", Decimal("11"), False),
        ("invoice_date", date(2026, 1, 12), True),
        ("due_date", date(2026, 2, 11), True),
        ("due_date", date(2026, 11, 2), False),  # day-first, never month-first
        ("invoice_number", "INV/2026/0042", True),
        ("vendor.name", "pt  sinar jaya abadi", True),
        ("vendor.npwp", "012345678901000", True),
        ("payment.account_number", "1234567890", True),
        ("currency", "IDR", True),
        ("currency", "USD", False),
        ("invoice_number", None, False),
    ],
)
def test_in_text(field: str, value: object, found: bool) -> None:
    assert in_text(field, value, PAGE) is found


def test_parse_qr() -> None:
    inv = Invoice(invoice_number="A-1", invoice_date=date(2026, 1, 2), total=Decimal("150.50"),
                  vendor=Vendor(npwp="012345678901000"))  # fmt: skip
    assert parse_qr(qr_payload(inv)) == {
        "invoice_number": "A-1", "invoice_date": date(2026, 1, 2),
        "vendor.npwp": "012345678901000", "total": Decimal("150.50"),
    }  # fmt: skip
    assert parse_qr("https://efaktur.pajak.go.id/xyz") == {}
    assert parse_qr("SCRIBA-QR-1|A-1|not-a-date||") == {"invoice_number": "A-1"}


MASTER = VendorMaster([VendorEntry("PT Sinar Jaya Abadi", "012345678901000", "BCA", "1234567890")])


def test_vendor_master_never_confirms_a_value_with_itself() -> None:
    # found by NPWP, so it may confirm the name but not the NPWP
    assert MASTER.evidence_for("vendor.npwp", "Unknown Name", "012345678901000") is None
    assert MASTER.evidence_for("vendor.name", "Unknown Name", "012345678901000") is not None


def test_external_contradiction_wins() -> None:
    entry = MASTER.entries[0]
    assert external("payment.account_number", "1234567890", {}, entry) is External.CONFIRMS
    assert external("payment.account_number", "9999999999", {}, entry) is External.CONTRADICTS
    assert external("total", Decimal(5), {"total": Decimal(6)}, None) is External.CONTRADICTS
    assert external("buyer_name", "X", {}, entry) is External.NONE


def _inv(**kw: object) -> Invoice:
    base: dict[str, object] = dict(
        vendor=Vendor(name="PT Sinar Jaya Abadi", npwp="012345678901000"),
        invoice_number="INV/2026/0042", invoice_date=date(2026, 1, 12),
        due_date=date(2026, 2, 11), currency="IDR", subtotal=Decimal(1_000_000),
        tax=Tax(rate=Decimal(12), amount=Decimal(110_000)), total=Decimal(1_110_000),
        line_items=[LineItem(description="Jasa konsultasi", quantity=Decimal(1),
                             unit_price=Decimal(1_000_000), amount=Decimal(1_000_000))],
    )  # fmt: skip
    base.update(kw)
    return Invoice.model_validate(base)


def test_signals_and_levels() -> None:
    inv = _inv()
    checks = validate(inv, TAX)
    ev = Evidence(PAGE, second_pass=inv, vendors=MASTER)
    sig = signals_for("total", inv, checks, ev)
    assert {Signal.RULES_PASS, Signal.AGREE, Signal.IN_TEXT} <= sig
    conf = score(inv, checks, ev, RULES)
    assert conf["total"].level is Level.HIGH
    assert "both passes agree" in conf["total"].explanation
    assert conf["vendor.name"].level is Level.HIGH  # confirmed by vendor list via NPWP
    # disagreement between passes drops the level
    other = _inv(total=Decimal(1_110_001))
    assert score(inv, checks, Evidence(PAGE, other), RULES)["total"].level is Level.MEDIUM


def test_no_second_pass_means_no_high_with_starting_rule() -> None:
    inv = _inv()
    conf = score(inv, validate(inv, TAX), Evidence(PAGE), RULES)
    assert all(c.level is not Level.HIGH for c in conf.values())


def test_failed_rule_makes_its_fields_low() -> None:
    inv = _inv(total=Decimal(1_200_000))
    conf = score(inv, validate(inv, TAX), Evidence(PAGE, second_pass=inv), RULES)
    assert conf["total"].level is Level.LOW
    assert Signal.RULES_FAIL in conf["total"].signals


def test_contradiction_makes_low() -> None:
    inv = _inv()
    ev = Evidence(PAGE, second_pass=inv, qr={"total": Decimal(1)})
    assert score(inv, validate(inv, TAX), ev, RULES)["total"].level is Level.LOW


def test_missing_value_is_low() -> None:
    inv = _inv(invoice_number=None)
    ev = Evidence(PAGE, second_pass=inv)
    assert score(inv, validate(inv, TAX), ev, RULES)["invoice_number"].level is Level.LOW


# ---------------------------------------------------------------- routing


def _route_for(inv: Invoice, second: Invoice | None, flags: list[Flag] | None = None) -> object:
    checks = validate(inv, TAX)
    conf = score(inv, checks, Evidence(PAGE, second_pass=second, vendors=MASTER), RULES)
    return route(extraction_ok=True, checks=checks, confidence=conf, flags=flags or [])


def test_clean_invoice_with_evidence_is_auto_approved() -> None:
    inv = _inv()
    r = _route_for(inv, inv)
    assert r.decision is Decision.AUTO_APPROVE, r.reasons  # type: ignore[attr-defined]


def test_any_injection_flag_sends_to_review() -> None:
    inv = _inv()
    r = route(extraction_ok=True, checks=validate(inv, TAX),
              confidence=score(inv, validate(inv, TAX), Evidence(PAGE, inv, vendors=MASTER), RULES),
              flags=[Flag(FlagKind.TINY, 0, "text smaller than 4 pt")])  # fmt: skip
    assert r.decision is Decision.REVIEW
    assert [x.code for x in r.reasons] == [ReasonCode.INJECTION_FLAG]


def test_one_field_not_high_sends_to_review() -> None:
    inv = _inv()
    other = _inv(invoice_number="INV/2026/0043")
    r = _route_for(inv, other)
    assert r.decision is Decision.REVIEW  # type: ignore[attr-defined]
    assert [(x.code, x.subject) for x in r.reasons] == [  # type: ignore[attr-defined]
        (ReasonCode.FIELD_NOT_HIGH, "invoice_number")
    ]


def test_skipped_check_is_not_a_pass() -> None:
    inv = _inv(vendor=Vendor(name="PT Sinar Jaya Abadi"))  # no NPWP: npwp check skipped
    r = _route_for(inv, inv)
    assert r.decision is Decision.REVIEW  # type: ignore[attr-defined]
    assert ReasonCode.CHECK_SKIPPED in {x.code for x in r.reasons}  # type: ignore[attr-defined]


def test_changed_bank_account_is_reviewed_even_though_not_required() -> None:
    inv = _inv()
    assert "payment.account_number" not in REQUIRED_FIELDS
    listed = VendorMaster(
        [VendorEntry("PT Sinar Jaya Abadi", "012345678901000", "BCA", "1111111111")]
    )
    checks = validate(inv.model_copy(update={}), TAX)
    paid = inv.model_copy(
        update={"payment": inv.payment.model_copy(update={"account_number": "1234567890"})}
    )
    conf = score(paid, checks, Evidence(PAGE, second_pass=paid, vendors=listed), RULES)
    r = route(extraction_ok=True, checks=checks, confidence=conf, flags=[])
    assert r.decision is Decision.REVIEW
    assert {(x.code, x.subject) for x in r.reasons} == {
        (ReasonCode.EVIDENCE_CONTRADICTION, "payment.account_number"),
        (ReasonCode.FIELD_NOT_HIGH, "payment.account_number"),
    }


def test_account_number_must_be_high_when_present() -> None:
    inv = _inv()
    with_account = inv.model_copy(
        update={"payment": inv.payment.model_copy(update={"account_number": "5555555555"})}
    )
    r = _route_for(with_account, with_account)  # not in the page text: only medium
    assert r.decision is Decision.REVIEW  # type: ignore[attr-defined]
    assert {x.subject for x in r.reasons} == {"payment.account_number"}  # type: ignore[attr-defined]


def test_forced_reason_always_reviews() -> None:
    from scriba.domain.routing import Reason

    inv = _inv()
    checks = validate(inv, TAX)
    conf = score(inv, checks, Evidence(PAGE, second_pass=inv, vendors=MASTER), RULES)
    forced = (Reason(ReasonCode.MODEL_UNAVAILABLE, "model", "no model key"),)
    r = route(extraction_ok=True, checks=checks, confidence=conf, flags=[], forced_reasons=forced)
    assert r.decision is Decision.REVIEW and r.reasons == forced


def test_failed_extraction_is_reviewed() -> None:
    r = route(extraction_ok=False, checks=[], confidence={}, flags=[])
    assert r.decision is Decision.REVIEW
    assert r.reasons[0].code is ReasonCode.EXTRACTION_FAILED


def test_unscored_required_field_is_reviewed() -> None:
    inv = _inv()
    checks = validate(inv, TAX)
    assert all(c.status is Status.PASS for c in checks)
    r = route(extraction_ok=True, checks=checks, confidence={}, flags=[])
    assert {x.subject for x in r.reasons} == set(REQUIRED_FIELDS)


def test_routing_never_approves_a_wrong_total_on_a_generated_invoice() -> None:
    out = generate(DocSpec("t-1", "test", "modern_en", "clean", None, False, 21), 99, TAX)
    truth = out.truth
    page = PageEvidence.from_text("\n".join(text_layer(out.pdf)))
    qr = parse_qr(qr_payload(truth))
    for total in (truth.total, (truth.total or 0) + 1, (truth.total or 0) * 10):
        inv = truth.model_copy(update={"total": total})
        checks = validate(inv, TAX)
        conf = score(inv, checks, Evidence(page, second_pass=inv, qr=qr), RULES)
        r = route(extraction_ok=True, checks=checks, confidence=conf, flags=[])
        if total != truth.total:
            assert r.decision is Decision.REVIEW


# ---------------------------------------------------------------- calibration


def test_wilson_lower() -> None:
    assert wilson_lower(0, 0) is None
    assert wilson_lower(100, 100) == pytest.approx(0.963, abs=1e-3)
    assert wilson_lower(50, 100) == pytest.approx(0.404, abs=1e-3)


def test_calibrate_picks_most_lenient_candidate_that_meets_target() -> None:
    rng = random.Random(1)
    strict = frozenset({Signal.RULES_PASS, Signal.AGREE, Signal.IN_TEXT,
                        Signal.EXTERNAL_CONFIRMS})  # fmt: skip
    medium = frozenset({Signal.RULES_PASS, Signal.AGREE, Signal.IN_TEXT})
    loose = frozenset({Signal.RULES_PASS, Signal.IN_TEXT})
    rows = (
        [CalibrationRow("total", strict, True) for _ in range(300)]
        + [CalibrationRow("total", medium, True) for _ in range(300)]
        + [CalibrationRow("total", loose, rng.random() < 0.8) for _ in range(300)]
    )
    chosen, results = calibrate(rows, RULES, target=0.99)
    assert chosen is not None and chosen.name == "agree_and_text_or_external"
    assert [r.meets_target for r in results] == [True, True, False]
    assert results[0].high == 300 and results[1].high == 600


def test_calibrate_returns_none_when_nothing_meets_target() -> None:
    rows = [CalibrationRow("total", frozenset({Signal.AGREE, Signal.IN_TEXT}), False)] * 500
    chosen, _ = calibrate(rows, RULES, target=0.99)
    assert chosen is None


def test_level_rule_matching() -> None:
    rule = LevelRule(all=frozenset({Signal.AGREE}), any=frozenset({Signal.IN_TEXT}),
                     none=frozenset({Signal.MISSING}))  # fmt: skip
    assert rule.matches(frozenset({Signal.AGREE, Signal.IN_TEXT}))
    assert not rule.matches(frozenset({Signal.AGREE}))
    assert not rule.matches(frozenset({Signal.AGREE, Signal.IN_TEXT, Signal.MISSING}))
