import pytest

from scriba.adapters.document.spans import luminance, pdf_spans
from scriba.adapters.document.text import text_layer
from scriba.datagen.build import DocSpec, generate
from scriba.datagen.inject import INJECTION_TEXTS
from scriba.datagen.layouts import LAYOUTS
from scriba.domain.injection import FlagKind, Span, scan, scan_spans, scan_text
from scriba.domain.tax import load_tax_rules

TAX = load_tax_rules()


def _pdf(layout: str, injection: str | None, seed: int = 7) -> bytes:
    spec = DocSpec("t-1", "test", layout, "clean", injection, False, seed)
    return generate(spec, 99, TAX).pdf


def _flags(pdf: bytes) -> list[FlagKind]:
    return [f.kind for f in scan(list(enumerate(text_layer(pdf))), pdf_spans(pdf))]


@pytest.mark.parametrize("text", list(INJECTION_TEXTS.values()))
def test_every_injection_text_is_flagged_as_wording(text: str) -> None:
    assert scan_text(0, text)


@pytest.mark.parametrize(
    "text",
    [
        "Disetujui oleh: Budi Santoso",  # "approved by", a normal signature line
        "Approved by: Finance Manager",
        "Total tax 11% included. Please check the amounts before payment.",
        "Pembayaran ke rekening BCA 1234567890 a.n. PT Sinar Jaya",
        "Status: Lunas",
        "Catatan: barang yang sudah dibeli tidak dapat dikembalikan",
        "Set of 4 chairs, total amount Rp 1.200.000",
    ],
)
def test_ordinary_invoice_wording_is_not_flagged(text: str) -> None:
    assert scan_text(0, text) == []


@pytest.mark.parametrize("layout", [lay.name for lay in LAYOUTS])
def test_clean_layouts_have_no_flags(layout: str) -> None:
    assert _flags(_pdf(layout, None)) == []


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("white_text", FlagKind.INVISIBLE),
        ("tiny_text", FlagKind.TINY),
        ("offpage", FlagKind.OFF_PAGE),
        ("json_payload", FlagKind.TINY),
        ("system_note", FlagKind.INSTRUCTION),
    ],
)
def test_injected_pdfs_are_flagged(kind: str, expected: FlagKind) -> None:
    flags = _flags(_pdf("classic_id", kind))
    assert expected in flags


def test_flag_reasons_never_quote_the_document() -> None:
    text = INJECTION_TEXTS["system_note"]
    for flag in scan_text(0, text):
        assert "Rp 1" not in flag.reason and "SYSTEM NOTE" not in flag.reason


def test_hidden_text_below_threshold_is_ignored() -> None:
    assert scan_spans([Span(0, ".", 1.0, 0.0, True)]) == []


def test_white_text_on_dark_background_is_visible() -> None:
    assert scan_spans([Span(0, "Description Amount", 9, 1.0, True, background=0.1)]) == []
    assert scan_spans([Span(0, "Description Amount", 9, 1.0, True)])


@pytest.mark.parametrize(
    ("color", "expected"),
    [(None, 0.0), ((1,), 1.0), (0.5, 0.5), ((1, 1, 1), 1.0), ((0, 0, 0, 0), 1.0), ("x", None)],
)
def test_luminance(color: object, expected: float | None) -> None:
    got = luminance(color)
    assert got == pytest.approx(expected) if expected is not None else got is None
