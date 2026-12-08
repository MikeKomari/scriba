"""Character styling from a PDF text layer, for the hidden-text part of the injection scan."""

from __future__ import annotations

import io
from collections.abc import Sequence
from typing import Any

import pdfplumber

from scriba.domain.injection import Span


def luminance(color: Any) -> float | None:
    """Relative luminance 0..1 of a pdfplumber fill colour (grey, RGB or CMYK)."""
    if color is None:
        return 0.0  # PDF default fill is black
    if isinstance(color, int | float):
        color = (color,)
    if not isinstance(color, Sequence) or isinstance(color, str):
        return None
    try:
        c = [float(v) for v in color]
    except (TypeError, ValueError):
        return None  # pattern or named colour space
    if len(c) == 1:
        return c[0]
    if len(c) == 3:
        r, g, b = c
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    if len(c) == 4:
        cy, m, y, k = c
        r, g, b = ((1 - v) * (1 - k) for v in (cy, m, y))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    return None


Key = tuple[float, float | None, bool, float, float]
Fill = tuple[float, float, float, float, float]  # x0, top, x1, bottom, luminance


def _background(ch: dict[str, Any], fills: list[Fill]) -> float:
    """Luminance of the last filled shape under the character's centre; white paper if none."""
    cx, cy = (ch["x0"] + ch["x1"]) / 2, (ch["top"] + ch["bottom"]) / 2
    bg = 1.0
    for x0, top, x1, bottom, lum in fills:  # drawing order: later shapes paint over earlier
        if x0 <= cx <= x1 and top <= cy <= bottom:
            bg = lum
    return bg


def _fills(page: Any) -> list[Fill]:
    out = []
    for r in page.rects:
        lum = luminance(r.get("non_stroking_color")) if r.get("fill") else None
        if lum is not None:
            out.append((float(r["x0"]), float(r["top"]), float(r["x1"]), float(r["bottom"]), lum))
    return out


def _key(ch: dict[str, Any], page: Any, fills: list[Fill]) -> Key:
    w, h = float(page.width), float(page.height)
    on_page = ch["x1"] > 0 and ch["x0"] < w and ch["bottom"] > 0 and ch["top"] < h
    return (
        round(float(ch["size"]), 1),
        luminance(ch.get("non_stroking_color")),
        bool(on_page),
        round(_background(ch, fills), 2),
        round(float(ch["top"])),
    )


def pdf_spans(pdf: bytes) -> list[Span]:
    """Group consecutive characters with the same size, colour and visibility into spans."""
    spans: list[Span] = []
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        for n, page in enumerate(doc.pages):
            # chars outside the crop box are kept by pdfplumber in page.chars
            fills = _fills(page)
            current: list[str] = []
            key: Key | None = None
            for ch in page.chars:
                k = _key(ch, page, fills)
                if k != key and current and key is not None:
                    spans.append(Span(n, "".join(current), key[0], key[1], key[2], key[3]))
                    current = []
                key = k
                current.append(str(ch["text"]))
            if current and key is not None:
                spans.append(Span(n, "".join(current), key[0], key[1], key[2], key[3]))
    return spans
