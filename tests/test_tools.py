import json
from decimal import Decimal
from functools import cache

import pytest
from PIL import Image

from scriba.adapters.document.text import render
from scriba.application.tools import DocumentContext, Toolbox
from scriba.datagen.build import DocSpec, generate
from scriba.datagen.render import qr_payload
from scriba.domain.evidence import VendorEntry, VendorMaster
from scriba.domain.tax import load_tax_rules

TAX = load_tax_rules()
OUT = generate(DocSpec("t-1", "test", "modern_en", "clean", None, False, 11), 99, TAX)


@cache
def _page(n: int) -> Image.Image:
    return render(OUT.pdf)[n]


MASTER = VendorMaster([VendorEntry("PT Sinar Jaya Abadi", "012345678901000", "BCA", "9876543210")])
BOX = Toolbox(DocumentContext(1, _page), TAX, MASTER)


def test_specs_cover_the_five_read_only_tools() -> None:
    assert [s.name for s in BOX.specs] == [
        "validate", "ocr_region", "decode_qr", "lookup_vendor", "calc",
    ]  # fmt: skip


def test_calc() -> None:
    r = BOX.call("calc", {"expression": "1000000 * 11 / 12 * 12 / 100"})
    assert r.ok and r.content == {"result": "110000"}


def test_validate_returns_checks() -> None:
    truth = json.loads(OUT.truth.model_dump_json())
    r = BOX.call("validate", {"invoice": truth})
    assert r.ok
    assert {c["status"] for c in r.content["checks"]} <= {"pass", "skipped"}
    truth["total"] = str(Decimal(truth["total"]) + 1000)
    bad = BOX.call("validate", {"invoice": truth})
    assert any(c["status"] == "fail" for c in bad.content["checks"])


def test_decode_qr() -> None:
    r = BOX.call("decode_qr", {"page": 1})
    assert r.ok and r.content == {"qr_codes": [qr_payload(OUT.truth)]}


def test_ocr_region_reads_text() -> None:
    r = BOX.call("ocr_region", {"page": 1, "x0": 0, "y0": 0, "x1": 1, "y1": 0.15})
    assert r.ok and r.content["text"]


def test_lookup_vendor_never_returns_payment_details() -> None:
    r = BOX.call("lookup_vendor", {"npwp": "01.234.567.8-901.000"})
    assert r.ok and r.content == {
        "known": True, "name": "PT Sinar Jaya Abadi", "npwp": "012345678901000",
    }  # fmt: skip
    assert "9876543210" not in r.to_json() and "BCA" not in r.to_json()
    assert BOX.call("lookup_vendor", {"name": "PT Tidak Ada"}).content == {"known": False}


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("delete_invoice", {}),  # no such tool: nothing can write or approve
        ("approve", {"id": 1}),
        ("calc", {"expression": "__import__('os').system('id')"}),
        ("calc", "1+1"),
        ("calc", {}),
        ("ocr_region", {"page": 9, "x0": 0, "y0": 0, "x1": 1, "y1": 1}),
        ("ocr_region", {"page": 1, "x0": 0.5, "y0": 0, "x1": 0.1, "y1": 1}),
        ("ocr_region", {"page": "1", "x0": 0, "y0": 0, "x1": 1, "y1": 1}),
        ("decode_qr", {"page": 0}),
        ("decode_qr", {"page": True}),
        ("lookup_vendor", {}),
        ("validate", {"invoice": "not an object"}),
        ("validate", {"invoice": {"total": "abc"}}),
        ("validate", {"invoice": {"x": "y" * 30_000}}),
    ],
)
def test_bad_calls_return_errors_and_never_raise(name: str, args: object) -> None:
    r = BOX.call(name, args)
    assert not r.ok and r.content["error"]


def test_tool_crash_becomes_an_error_result() -> None:
    def broken(_: int) -> Image.Image:
        raise RuntimeError("disk on fire")

    box = Toolbox(DocumentContext(1, broken), TAX, None)
    r = box.call("decode_qr", {"page": 1})
    assert not r.ok and r.content == {"error": "tool failed (RuntimeError)"}
    assert box.call("lookup_vendor", {"name": "x"}).content["known"] is False
