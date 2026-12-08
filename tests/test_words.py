import pytest

from scriba.adapters.document.text import render
from scriba.adapters.document.words import Box, decode_qr, layer_words, ocr_region, ocr_words
from scriba.datagen.build import DocSpec, generate
from scriba.datagen.render import qr_payload
from scriba.domain.normalize import parse_amount
from scriba.domain.tax import load_tax_rules

TAX = load_tax_rules()


def _doc(layout: str = "modern_en") -> tuple[bytes, object]:
    out = generate(DocSpec("t-1", "test", layout, "clean", None, False, 11), 99, TAX)
    return out.pdf, out.truth


def test_box_must_be_fractions() -> None:
    with pytest.raises(ValueError):
        Box(0.5, 0.1, 0.4, 0.2)
    with pytest.raises(ValueError):
        Box(0, 0, 1.2, 1)


def test_layer_words_have_page_fraction_boxes() -> None:
    pdf, truth = _doc()
    words = layer_words(pdf)
    assert words
    assert all(0 <= w.box.x0 < w.box.x1 <= 1 and 0 <= w.box.y0 < w.box.y1 <= 1 for w in words)
    assert any(truth.invoice_number in w.text for w in words)  # type: ignore[attr-defined]


def test_ocr_words_and_region_read_the_total() -> None:
    pdf, truth = _doc("classic_id")
    total = truth.total  # type: ignore[attr-defined]
    img = render(pdf)[0]
    words = ocr_words(img, 0)
    assert words and all(w.confidence is not None for w in words)
    hits = [w for w in words if parse_amount(w.text) == total]
    assert hits, "total not found among OCR words"
    b = hits[-1].box
    pad = 0.01
    region = Box(max(b.x0 - pad, 0), max(b.y0 - pad, 0), min(b.x1 + pad, 1), min(b.y1 + pad, 1))
    # a table border can come through as a stray character; the number token must be exact
    assert total in [parse_amount(tok) for tok in ocr_region(img, region).split()]


def test_tiny_region_reads_nothing() -> None:
    pdf, _ = _doc()
    assert ocr_region(render(pdf)[0], Box(0.5, 0.5, 0.5001, 0.5001)) == ""


def test_decode_qr_returns_the_printed_payload() -> None:
    pdf, truth = _doc("modern_en")
    assert decode_qr(render(pdf)[0]) == [qr_payload(truth)]  # type: ignore[arg-type]


def test_decode_qr_on_page_without_qr() -> None:
    pdf, _ = _doc("classic_id")
    assert decode_qr(render(pdf)[0]) == []
