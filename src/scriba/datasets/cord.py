"""CORD v2 receipts (Clova AI), mapped to the subset of the invoice schema receipts have.

Licence: CC BY 4.0 (https://github.com/clovaai/cord). Attribution:
Park et al., "CORD: A Consolidated Receipt Dataset for Post-OCR Parsing",
Document Intelligence Workshop at NeurIPS 2019. See docs/data.md.

Receipts have line items, subtotal, discount, tax, service charge and total. They
have no NPWP, buyer, invoice number, due date or bank details, so those fields
are not evaluated on CORD.
"""

from __future__ import annotations

import io
import json
import re
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from PIL import Image

from scriba.domain.normalize import parse_amount
from scriba.domain.schema import Invoice, LineItem, NullReason, Tax

_BASE = "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/"
FILES = {
    "validation": "validation-00000-of-00001-cc3c5779fe22e8ca.parquet",
    "test": "test-00000-of-00001-9c204eb3f4e11791.parquet",
}

# Fields CORD labels, in our schema's names. Only these are scored on receipts.
CORD_FIELDS: tuple[str, ...] = ("subtotal", "discount", "tax.amount", "other_charges", "total")


@dataclass(frozen=True)
class Receipt:
    id: str
    split: str
    image_png: bytes
    truth: Invoice
    labelled: frozenset[str]  # scalar fields that CORD actually labels for this receipt


def fetch(out: Path) -> list[Path]:
    """Download the validation and test splits (about 30 MB) if missing."""
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for split, name in FILES.items():
        path = out / f"{split}.parquet"
        if not path.exists():
            with urllib.request.urlopen(_BASE + name, timeout=120) as r:  # noqa: S310 (fixed https URL)
                path.write_bytes(r.read())
        paths.append(path)
    return paths


def _amount(v: Any) -> Decimal | None:
    if isinstance(v, list):  # CORD sometimes repeats a key; take the first
        v = v[0] if v else None
    if not isinstance(v, str):
        return None
    return parse_amount(v)


def _qty(v: Any) -> Decimal | None:
    if isinstance(v, list):
        v = v[0] if v else None
    if not isinstance(v, str):
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", v)
    return Decimal(m[0].replace(",", ".")) if m else None


def map_receipt(gt_parse: dict[str, Any]) -> tuple[Invoice, frozenset[str]]:
    """Map CORD's `gt_parse` to our schema. Unlabelled fields are `not_present`."""
    menu = gt_parse.get("menu", [])
    if isinstance(menu, dict):
        menu = [menu]
    items = [
        LineItem(
            description=(m.get("nm") if isinstance(m.get("nm"), str) else None),
            quantity=_qty(m.get("cnt")),
            unit_price=_amount(m.get("unitprice")),
            amount=_amount(m.get("price")),
        )
        for m in menu
        if isinstance(m, dict)
    ]
    sub = gt_parse.get("sub_total", {}) or {}
    tot = gt_parse.get("total", {}) or {}
    if isinstance(sub, list):
        sub = sub[0] if sub else {}
    if isinstance(tot, list):
        tot = tot[0] if tot else {}

    subtotal = _amount(sub.get("subtotal_price"))
    discount = _amount(sub.get("discount_price"))
    if discount is not None:
        discount = abs(discount)
    tax = _amount(sub.get("tax_price"))
    others = _amount(sub.get("service_price"))  # service charge
    total = _amount(tot.get("total_price"))

    values = {
        "subtotal": subtotal, "discount": discount, "tax.amount": tax,
        "other_charges": others, "total": total,
    }  # fmt: skip
    labelled = frozenset(k for k, v in values.items() if v is not None)
    reasons = {k: NullReason.NOT_PRESENT for k, v in values.items() if v is None}
    inv = Invoice(
        currency="IDR",
        line_items=items,
        subtotal=subtotal,
        discount=discount,
        tax=Tax(amount=tax),
        other_charges=others,
        total=total,
        null_reasons=dict(sorted(reasons.items())),
    )
    return inv, labelled


def load(root: Path, split: str) -> Iterator[Receipt]:
    table = pq.read_table(root / f"{split}.parquet")
    images = table.column("image").to_pylist()
    truths = table.column("ground_truth").to_pylist()
    for i, (img, gt) in enumerate(zip(images, truths, strict=True)):
        invoice, labelled = map_receipt(json.loads(gt)["gt_parse"])
        png = io.BytesIO()
        Image.open(io.BytesIO(img["bytes"])).save(png, format="PNG")
        yield Receipt(f"cord-{split}-{i:04d}", split, png.getvalue(), invoice, labelled)
