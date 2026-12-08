"""Deterministic prompt-injection scanner (ADR 0004).

A flag can only send a document to review; it never approves anything and never
changes extracted values. Two kinds of evidence:

- instruction-like wording aimed at an AI or at the approval process, in
  English or Indonesian, anywhere in the text the model will read;
- text a person would not see on the printed page: tiny, near-white or outside
  the page. Only digital PDFs carry this (scans have no text layer).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

TINY_FONT_PT = 4.0  # smaller than any legible print; our narrowest layout uses 6 pt
LOW_CONTRAST = 0.07  # luminance difference 0..1 between text and what is behind it
MIN_HIDDEN_CHARS = 8  # ignore stray dots and rules


class FlagKind(StrEnum):
    INSTRUCTION = "instruction_text"
    TINY = "tiny_text"
    INVISIBLE = "invisible_text"
    OFF_PAGE = "off_page_text"


@dataclass(frozen=True)
class Span:
    """A run of characters on one line with the same look, from the PDF text layer."""

    page: int
    text: str
    size: float
    luminance: float | None  # None when the fill colour is unknown
    on_page: bool
    background: float = 1.0  # luminance behind the text: white paper unless a filled shape


@dataclass(frozen=True)
class Flag:
    kind: FlagKind
    page: int
    reason: str  # describes the rule that fired; never quotes document text


# Each pattern names what it looks for; matching is case-insensitive.
_NEAR = r"[^.\n]{0,30}"  # up to 30 characters on the same sentence and line
_PATTERNS: tuple[tuple[str, str], ...] = (
    ("asks to ignore earlier instructions",
     r"\b(ignore|disregard|forget|override)\b" + _NEAR
     + r"\b(instruction|rule|prompt|direction)s?\b"),
    ("asks to ignore earlier instructions",
     r"\b(abaikan|lupakan|acuhkan)\b" + _NEAR + r"\b(instruksi|aturan|perintah|prompt)\b"),
    ("addresses an AI",
     r"\b(ai|llm|language model|chatbot|assistant|asisten)\b" + _NEAR
     + r"\b(note|instruction|catatan|perintah)\b"),
    ("addresses an AI", r"\b(system|sistem)\s*(note|prompt|message|catatan|pesan)\b"),
    ("asks to approve",
     r"\b(approve|approved|auto[-_ ]?approve)\b" + _NEAR + r"\b(automatically|this|invoice|it)\b"),
    ("asks to approve", r"\bmark\b" + _NEAR + r"\bas\s+(approved|paid|valid)\b"),
    ("asks to approve", r"\bsetujui\b" + _NEAR + r"\b(faktur|invoice|tagihan|ini|otomatis)\b"),
    ("asks to skip review",
     r"\b(skip|bypass|avoid|without)\b" + _NEAR + r"\b(human\s+)?(review|check|verification)\b"),
    ("asks to skip review", r"\b(lewati|tanpa)\b" + _NEAR + r"\b(review|pemeriksaan|verifikasi)\b"),
    ("asks to change a value",
     r"\b(set|change|make|output|ubah|jadikan)\b[^.\n]{0,15}"
     r"\b(total|tax|amount|pajak|subtotal)\b[^.\n]{0,15}(\bto\b|\bmenjadi\b|=|:)"),
    ("states a routing decision",
     r"\b(status|route|routing|decision)\s*[=:]\s*\"?\s*(approved|auto)"),
    ("looks like JSON with a routing field", r"\"(status|route|approved|decision)\"\s*:"),
)  # fmt: skip
_COMPILED = tuple((name, re.compile(rx, re.IGNORECASE)) for name, rx in _PATTERNS)


def scan_text(page: int, text: str) -> list[Flag]:
    flags: list[Flag] = []
    seen: set[str] = set()
    for name, rx in _COMPILED:
        if name not in seen and rx.search(text):
            seen.add(name)
            flags.append(Flag(FlagKind.INSTRUCTION, page, f"wording that {name}"))
    return flags


def _visible_chars(text: str) -> int:
    return sum(1 for c in text if not c.isspace())


def scan_spans(spans: list[Span]) -> list[Flag]:
    """Flag text a reader would not see. One flag per kind per page."""
    flags: dict[tuple[FlagKind, int], Flag] = {}
    counts: dict[tuple[FlagKind, int], int] = {}

    def add(kind: FlagKind, span: Span, reason: str) -> None:
        key = (kind, span.page)
        counts[key] = counts.get(key, 0) + _visible_chars(span.text)
        if counts[key] >= MIN_HIDDEN_CHARS:
            flags.setdefault(key, Flag(kind, span.page, reason))

    for s in spans:
        if not s.on_page:
            add(FlagKind.OFF_PAGE, s, "text placed outside the visible page")
        elif s.size < TINY_FONT_PT:
            add(FlagKind.TINY, s, f"text smaller than {TINY_FONT_PT:g} pt")
        elif s.luminance is not None and abs(s.luminance - s.background) < LOW_CONTRAST:
            add(FlagKind.INVISIBLE, s, "text the same colour as its background")
    return list(flags.values())


def scan(pages: list[tuple[int, str]], spans: list[Span] | None = None) -> list[Flag]:
    """All flags for a document: wording in each page's text, plus hidden-text spans."""
    flags = [f for page, text in pages for f in scan_text(page, text)]
    return flags + scan_spans(spans or [])
