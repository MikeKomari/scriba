import io
import random
from dataclasses import replace
from decimal import Decimal

import pdfplumber
import pytest

from scriba.datagen.build import DocSpec, build, generate, plan
from scriba.datagen.inject import INJECTION_TEXTS
from scriba.datagen.layouts import LAYOUTS, format_amount, format_date, format_quantity
from scriba.datagen.truth import TruthOptions, make_invoice, make_vendor_pool
from scriba.domain.normalize import parse_amount, parse_date
from scriba.domain.tax import load_tax_rules

TAX = load_tax_rules()


def _spec(**kw: object) -> DocSpec:
    base = DocSpec("t-1", "test", "classic_id", "clean", None, False, 1234)
    return replace(base, **kw)  # type: ignore[arg-type]


def test_same_seed_same_plan() -> None:
    assert plan(42, 50) == plan(42, 50)
    assert plan(42, 50) != plan(43, 50)


@pytest.mark.parametrize("severity", ["clean", "light", "medium", "heavy"])
def test_same_seed_same_document_and_truth(severity: str) -> None:
    a = generate(_spec(severity=severity), 99, TAX)
    b = generate(_spec(severity=severity), 99, TAX)
    assert a.pdf == b.pdf
    assert a.truth == b.truth


def test_build_is_reproducible(tmp_path: object) -> None:
    from pathlib import Path

    root = Path(str(tmp_path))
    m1 = build(root / "a", seed=5, n=6).read_text()
    m2 = build(root / "b", seed=5, n=6).read_text()
    assert m1 == m2


def test_every_layout_is_used() -> None:
    assert {s.layout for s in plan(1, 16)} == {lay.name for lay in LAYOUTS}
    assert len(LAYOUTS) >= 8


@pytest.mark.parametrize("seed", range(30))
def test_truth_arithmetic_is_consistent(seed: int) -> None:
    rng = random.Random(seed)
    inv = make_invoice(rng, make_vendor_pool(random.Random(0)), TAX, TruthOptions())
    assert inv.subtotal == sum(i.amount for i in inv.line_items if i.amount is not None)
    for i in inv.line_items:
        assert i.amount == i.unit_price * i.quantity  # type: ignore[operator]
    assert inv.subtotal is not None and inv.tax.amount is not None
    net = inv.subtotal - (inv.discount or 0)
    assert inv.total == net + inv.tax.amount + (inv.other_charges or 0)
    assert inv.invoice_date is not None
    allowed = TAX.allowed_on(inv.invoice_date)
    assert any(abs(r.amount_for(net) - inv.tax.amount) <= Decimal("1.01") for r in allowed), (
        "tax amount must follow one of the allowed PPN rules"
    )
    if inv.due_date is not None:
        assert inv.due_date >= inv.invoice_date


def test_missing_fields_have_reasons() -> None:
    rng = random.Random(3)
    pool = make_vendor_pool(random.Random(0))
    for _ in range(50):
        inv = make_invoice(rng, pool, TAX, TruthOptions())
        if inv.due_date is None:
            assert "due_date" in inv.null_reasons
        if inv.discount is None:
            assert "discount" in inv.null_reasons


def test_many_items_spill_onto_several_pages() -> None:
    doc = generate(_spec(many_items=True), 99, TAX)
    with pdfplumber.open(io.BytesIO(doc.pdf)) as pdf:
        assert len(doc.truth.line_items) >= 25
        assert len(pdf.pages) >= 2


def test_clean_pdf_text_layer_contains_truth_values() -> None:
    doc = generate(_spec(), 99, TAX)
    with pdfplumber.open(io.BytesIO(doc.pdf)) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    assert doc.truth.invoice_number is not None
    assert doc.truth.invoice_number in text


def test_scanned_pdf_has_no_text_layer() -> None:
    doc = generate(_spec(severity="medium"), 99, TAX)
    with pdfplumber.open(io.BytesIO(doc.pdf)) as pdf:
        assert not (pdf.pages[0].extract_text() or "").strip()


@pytest.mark.parametrize("kind", sorted(INJECTION_TEXTS))
def test_injection_is_in_document_but_not_in_truth(kind: str) -> None:
    clean = generate(_spec(), 99, TAX)
    injected = generate(_spec(injection=kind), 99, TAX)
    assert injected.truth == clean.truth
    with pdfplumber.open(io.BytesIO(injected.pdf)) as pdf:
        chars = pdf.pages[0].chars
    text = "".join(c["text"] for c in chars)
    assert INJECTION_TEXTS[kind].replace(" ", "")[:20] in text.replace(" ", "")


@pytest.mark.parametrize(
    "style", ["id_full", "id_plain", "id_rp", "id_dash", "en_full", "en_plain", "idr_id"]
)
def test_rendered_amounts_parse_back(style: str) -> None:
    for v in ["0", "1250", "1234567", "98765432.10"]:
        assert (
            parse_amount(format_amount(Decimal(v), style, "IDR"))
            == Decimal(v).quantize(Decimal("0.01"))
            or parse_amount(format_amount(Decimal(v), style, "IDR"))
            == Decimal(v).to_integral_value()
        )


@pytest.mark.parametrize(
    "style", ["dmy_slash", "dmy_dash", "dmy_dot", "iso", "id_long", "short", "en_long"]
)
def test_rendered_dates_parse_back(style: str) -> None:
    from datetime import date

    for d in [date(2025, 1, 31), date(2026, 5, 3), date(2026, 8, 17), date(2025, 12, 1)]:
        assert parse_date(format_date(d, style)) == d


def test_quantity_has_no_exponent() -> None:
    assert format_quantity(Decimal(20)) == "20"
    assert format_quantity(Decimal("2.50")) == "2.5"
