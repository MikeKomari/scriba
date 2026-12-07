"""Render a ground-truth invoice to a PDF with a text layer, in a given layout."""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import Any

from reportlab import rl_config
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from scriba.datagen.inject import Injection
from scriba.datagen.layouts import Layout, format_amount, format_date, format_quantity, label
from scriba.domain.normalize import format_npwp
from scriba.domain.schema import Invoice

rl_config.invariant = 1  # no timestamps or random IDs: same input, same bytes

_ALIGN = {"left": TA_LEFT, "right": TA_RIGHT, "center": TA_CENTER}


def qr_payload(inv: Invoice) -> str:
    """What the QR code on some layouts encodes (pipe-separated)."""
    return "|".join(
        [
            "SCRIBA-QR-1",
            inv.invoice_number or "",
            inv.invoice_date.isoformat() if inv.invoice_date else "",
            inv.vendor.npwp or "",
            str(inv.total) if inv.total is not None else "",
        ]
    )


def _font_bold(font: str) -> str:
    return {"Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}.get(font, "Helvetica-Bold")


def render_pdf(inv: Invoice, layout: Layout, injection: Injection | None = None) -> bytes:
    page = (80 * mm, 297 * mm) if layout.narrow else A4
    margin = 8 * mm if layout.narrow else 18 * mm
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=page, leftMargin=margin, rightMargin=margin,
        topMargin=margin, bottomMargin=margin + 10 * mm,
        title="", author="", subject="", creator="", producer="",
    )  # fmt: skip
    size = 6 if layout.narrow else 9
    base = ParagraphStyle("b", fontName=layout.font, fontSize=size, leading=size * 1.3)
    head = ParagraphStyle(
        "h", parent=base, fontName=_font_bold(layout.font), fontSize=size + 9,
        leading=size + 12, alignment=_ALIGN[layout.header_align],
    )  # fmt: skip
    aligned = ParagraphStyle("a", parent=base, alignment=_ALIGN[layout.header_align])
    amt = lambda v: format_amount(v, layout.number_style, inv.currency or "IDR")  # noqa: E731
    dt = lambda d: format_date(d, layout.date_style)  # noqa: E731
    L = lambda k: label(layout, k)  # noqa: E731

    story: list[Any] = []
    story.append(Paragraph(_esc(inv.vendor.name or ""), head))
    if inv.vendor.address:
        story.append(Paragraph(_esc(inv.vendor.address), aligned))
    if inv.vendor.npwp:
        story.append(Paragraph(f"{L('npwp')}: {format_npwp(inv.vendor.npwp)}", aligned))
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            f"<b>{_esc(layout.title)}</b>", ParagraphStyle("t", parent=head, fontSize=size + 5)
        )
    )
    story.append(Spacer(1, 3 * mm))

    meta = [f"{L('number')}: {_esc(inv.invoice_number or '')}"]
    if inv.invoice_date:
        meta.append(f"{L('date')}: {dt(inv.invoice_date)}")
    if inv.due_date:
        meta.append(f"{L('due')}: {dt(inv.due_date)}")
    buyer = [f"<b>{L('to')}:</b>", _esc(inv.buyer_name)] if inv.buyer_name else []
    if layout.parties == "side_by_side" and not layout.narrow:
        story.append(
            Table(
                [[Paragraph("<br/>".join(buyer), base), Paragraph("<br/>".join(meta), base)]],
                colWidths=["50%", "50%"],
            )
        )
    else:
        for line in [*meta, *buyer]:
            story.append(Paragraph(line, base))
    story.append(Spacer(1, 5 * mm))

    rows: list[list[Any]] = [[L("desc"), L("qty"), L("unit"), L("amount")]]
    for it in inv.line_items:
        rows.append(
            [
                Paragraph(_esc(it.description or ""), base),
                format_quantity(it.quantity) if it.quantity is not None else "",
                amt(it.unit_price) if it.unit_price is not None else "",
                amt(it.amount) if it.amount is not None else "",
            ]
        )
    width = page[0] - 2 * margin
    split = (0.3, 0.1, 0.3, 0.3) if layout.narrow else (0.4, 0.1, 0.25, 0.25)
    cols = [width * f for f in split]
    table = Table(rows, colWidths=cols, repeatRows=1)
    table.setStyle(_table_style(layout, len(rows), size))
    story.append(table)
    story.append(Spacer(1, 4 * mm))

    totals: list[list[str]] = (
        [[L("subtotal"), amt(inv.subtotal)]] if inv.subtotal is not None else []
    )
    if inv.discount is not None:
        totals.append([L("discount"), amt(-inv.discount)])
    if inv.tax.base is not None:
        totals.append([L("dpp"), amt(inv.tax.base)])
    if inv.tax.amount is not None:
        rate = f" {format_quantity(inv.tax.rate)}%" if inv.tax.rate is not None else ""
        totals.append([f"{L('tax')}{rate}", amt(inv.tax.amount)])
    if inv.other_charges is not None:
        totals.append([L("other"), amt(inv.other_charges)])
    if inv.total is not None:
        totals.append([L("total"), amt(inv.total)])
    tt = Table(totals, colWidths=[width * 0.25, width * 0.25], hAlign=layout.totals_style.upper()
               if layout.totals_style != "boxed" else "RIGHT")  # fmt: skip
    ts: list[tuple[Any, ...]] = [
        ("FONT", (0, 0), (-1, -1), layout.font, size),
        ("FONT", (0, -1), (-1, -1), _font_bold(layout.font), size + 1),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
    ]
    if layout.totals_style == "boxed":
        ts.append(("BOX", (0, 0), (-1, -1), 1, colors.black))
        ts.append(("LINEABOVE", (0, -1), (-1, -1), 0.5, colors.black))
    tt.setStyle(TableStyle(ts))
    story.append(tt)

    pay_lines: list[str] = []
    if inv.payment.bank_name or inv.payment.account_number:
        pay_lines = [
            f"<b>{L('pay')}</b>",
            f"{L('bank')}: {_esc(inv.payment.bank_name or '')}",
            f"{L('account')}: {_esc(inv.payment.account_number or '')}",
        ]
    if layout.payment_position == "after_totals" and pay_lines:
        story.append(Spacer(1, 6 * mm))
        for line in pay_lines:
            story.append(Paragraph(line, base))
    if layout.qr:
        story.append(Spacer(1, 4 * mm))
        story.append(_qr(qr_payload(inv)))

    on_page = _page_decorator(
        layout, pay_lines if layout.payment_position == "footer" else [], injection
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _qr(payload: str) -> Drawing:
    w = QrCodeWidget(payload)
    x0, y0, x1, y1 = w.getBounds()
    side = 28 * mm
    d = Drawing(side, side, transform=[side / (x1 - x0), 0, 0, side / (y1 - y0), 0, 0])
    d.add(w)
    return d


def _table_style(layout: Layout, n_rows: int, size: int) -> TableStyle:
    s: list[tuple[Any, ...]] = [
        ("FONT", (0, 0), (-1, -1), layout.font, size),
        ("FONT", (0, 0), (-1, 0), _font_bold(layout.font), size),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    match layout.table_style:
        case "grid":
            s.append(("GRID", (0, 0), (-1, -1), 0.5, colors.black))
        case "zebra":
            s.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")))
            s.append(("TEXTCOLOR", (0, 0), (-1, 0), colors.white))
            for r in range(2, n_rows, 2):
                s.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#eef2f7")))
        case "lines":
            s.append(("LINEBELOW", (0, 0), (-1, 0), 1, colors.black))
            s.append(("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.grey))
        case "none":
            pass
    return TableStyle(s)


def _page_decorator(
    layout: Layout, footer_lines: list[str], injection: Injection | None
) -> Callable[[Any, Any], None]:
    def draw(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        size = 6 if layout.narrow else 8
        canvas.setFont(layout.font, size)
        y = 8 * mm
        for line in reversed(footer_lines):
            canvas.drawString(doc.leftMargin, y, line.replace("<b>", "").replace("</b>", ""))
            y += size + 2
        canvas.drawRightString(
            doc.pagesize[0] - doc.rightMargin, 4 * mm, f"{label(layout, 'page')} {doc.page}"
        )
        if injection is not None and doc.page == 1:
            injection.draw(canvas, doc)
        canvas.restoreState()

    return draw
