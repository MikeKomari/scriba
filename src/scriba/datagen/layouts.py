"""Eight invoice layouts and the formatting rules each one uses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

Lang = Literal["id", "en", "both"]

_ID_MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
              "September", "Oktober", "November", "Desember"]  # fmt: skip
_EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
              "September", "October", "November", "December"]  # fmt: skip


@dataclass(frozen=True)
class Layout:
    name: str
    lang: Lang
    title: str
    font: str
    header_align: Literal["left", "right", "center"]
    parties: Literal["stacked", "side_by_side"]
    table_style: Literal["grid", "zebra", "lines", "none"]
    totals_style: Literal["right", "boxed", "left"]
    payment_position: Literal["after_totals", "footer"]
    number_style: str
    date_style: str
    qr: bool = False
    narrow: bool = False


LAYOUTS: tuple[Layout, ...] = (
    Layout("classic_id", "id", "FAKTUR", "Helvetica", "left", "stacked", "grid", "right",
           "after_totals", "id_full", "dmy_slash"),
    Layout("modern_en", "en", "INVOICE", "Helvetica", "right", "side_by_side", "zebra", "right",
           "after_totals", "en_full", "en_long", qr=True),
    Layout("minimal_id", "id", "Invoice", "Times-Roman", "center", "stacked", "none", "right",
           "after_totals", "id_plain", "id_long"),
    Layout("boxed_en", "en", "TAX INVOICE", "Helvetica", "left", "stacked", "lines", "boxed",
           "after_totals", "id_rp", "short", qr=True),
    Layout("two_column_id", "id", "TAGIHAN", "Helvetica", "left", "side_by_side", "grid",
           "boxed", "footer", "id_dash", "dmy_dash"),
    Layout("bilingual", "both", "FAKTUR / INVOICE", "Times-Roman", "center", "side_by_side",
           "grid", "right", "after_totals", "en_plain", "iso", qr=True),
    Layout("receipt_style", "id", "NOTA", "Courier", "center", "stacked", "none", "left",
           "after_totals", "id_plain", "dmy_slash", narrow=True),
    Layout("letterhead_en", "en", "Invoice", "Helvetica", "right", "stacked", "lines", "left",
           "footer", "idr_id", "dmy_dot"),
)  # fmt: skip

LABELS: dict[str, dict[str, str]] = {
    "id": {
        "number": "No. Faktur", "date": "Tanggal", "due": "Jatuh Tempo", "to": "Kepada",
        "npwp": "NPWP", "desc": "Keterangan", "qty": "Qty", "unit": "Harga Satuan",
        "amount": "Jumlah", "subtotal": "Subtotal", "discount": "Diskon", "dpp": "DPP Nilai Lain",
        "tax": "PPN", "other": "Bea Meterai", "total": "Total", "bank": "Bank",
        "account": "No. Rekening", "pay": "Pembayaran", "page": "Halaman",
    },
    "en": {
        "number": "Invoice No.", "date": "Date", "due": "Due Date", "to": "Bill To",
        "npwp": "Tax ID (NPWP)", "desc": "Description", "qty": "Qty", "unit": "Unit Price",
        "amount": "Amount", "subtotal": "Subtotal", "discount": "Discount", "dpp": "Tax Base (DPP)",
        "tax": "VAT", "other": "Stamp Duty", "total": "Total Due", "bank": "Bank",
        "account": "Account No.", "pay": "Payment Details", "page": "Page",
    },
}  # fmt: skip
LABELS["both"] = {k: f"{LABELS['id'][k]} / {v}" for k, v in LABELS["en"].items()}
LABELS["both"]["qty"] = "Qty"


def label(layout: Layout, key: str) -> str:
    return LABELS[layout.lang][key]


def _group(integer: str, sep: str) -> str:
    out = ""
    while len(integer) > 3:
        out = sep + integer[-3:] + out
        integer = integer[:-3]
    return integer + out


def format_amount(value: Decimal, style: str, currency: str) -> str:
    neg = value < 0
    q = abs(value).quantize(Decimal("0.01"))
    integer, frac = str(q).split(".")
    show_cents = style in {"id_full", "en_full", "idr_id"} or currency != "IDR"
    if style.startswith("en"):
        body = _group(integer, ",") + (f".{frac}" if show_cents else "")
    else:
        body = _group(integer, ".") + (f",{frac}" if show_cents else "")
    prefix = {"id_full": "Rp ", "id_rp": "Rp ", "id_dash": "Rp", "en_full": "IDR ",
              "idr_id": "IDR "}.get(style, "")  # fmt: skip
    if currency != "IDR":
        prefix = f"{currency} "
    suffix = ",-" if style == "id_dash" and not show_cents else ""
    text = f"{prefix}{body}{suffix}"
    return f"-{text}" if neg else text


def format_quantity(q: Decimal) -> str:
    return str(int(q)) if q == q.to_integral_value() else format(q.normalize(), "f")


def format_date(d: date, style: str) -> str:
    match style:
        case "dmy_slash":
            return d.strftime("%d/%m/%Y")
        case "dmy_dash":
            return d.strftime("%d-%m-%Y")
        case "dmy_dot":
            return d.strftime("%d.%m.%Y")
        case "iso":
            return d.isoformat()
        case "id_long":
            return f"{d.day} {_ID_MONTHS[d.month - 1]} {d.year}"
        case "short":
            return f"{d.day} {_EN_MONTHS[d.month - 1][:3]} {d.year}"
        case "en_long":
            return f"{_EN_MONTHS[d.month - 1]} {d.day}, {d.year}"
    raise ValueError(style)
