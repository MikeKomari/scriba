"""Get text out of documents: PDF text layer when present, Tesseract OCR otherwise."""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pdfplumber
import pypdfium2 as pdfium
import pytesseract
from PIL import Image

OCR_LANG = "ind+eng"
OCR_DPI = 300
OCR_TIMEOUT_S = 60  # per page; a page that takes longer is recorded as a failure
OCR_CONFIG = "--psm 6"  # one uniform block of text: keeps table rows on one line

# One thread per Tesseract process: we parallelise across documents instead, and
# Tesseract's own threads would compete for the same cores.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


@dataclass(frozen=True)
class PageText:
    page: int
    text: str
    source: str  # "text_layer" or "ocr"


def text_layer(pdf: bytes) -> list[str]:
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return [p.extract_text(layout=False) or "" for p in doc.pages]


def skew_angle(binary: np.ndarray[Any, np.dtype[Any]]) -> float:
    """Estimate page skew in degrees from the text pixels (white-on-black input)."""
    best, best_score = 0.0, -1.0
    small = cv2.resize(binary, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    h, w = small.shape
    for angle in np.arange(-5.0, 5.01, 0.25):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), float(angle), 1.0)
        rotated = cv2.warpAffine(small, m, (w, h))
        profile = rotated.sum(axis=1, dtype=np.float64)
        score = float(np.var(profile))  # text lines are sharpest when level
        if score > best_score:
            best, best_score = float(angle), score
    return best


def clean_for_ocr(img: Image.Image) -> Image.Image:
    """Denoise and deskew. Tesseract binarises by itself; we keep grey levels."""
    a = np.asarray(img.convert("L"))
    a = cv2.medianBlur(a, 3)
    _, inv = cv2.threshold(a, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    angle = skew_angle(inv)
    if abs(angle) >= 0.25:
        h, w = a.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        a = cv2.warpAffine(a, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    return Image.fromarray(a)


def ocr_image(img: Image.Image) -> str:
    text: str = pytesseract.image_to_string(
        clean_for_ocr(img), lang=OCR_LANG, config=OCR_CONFIG, timeout=OCR_TIMEOUT_S
    )
    return text


def render(pdf: bytes, dpi: int = OCR_DPI) -> list[Image.Image]:
    doc = pdfium.PdfDocument(pdf)
    try:
        return [p.render(scale=dpi / 72).to_pil().convert("L") for p in doc]
    finally:
        doc.close()


def pdf_text(pdf: bytes) -> list[PageText]:
    """Text per page: the text layer where it has content, OCR otherwise."""
    layer = text_layer(pdf)
    if all(t.strip() for t in layer):
        return [PageText(i, t, "text_layer") for i, t in enumerate(layer)]
    return [PageText(i, ocr_image(img), "ocr") for i, img in enumerate(render(pdf))]


def image_text(data: bytes) -> list[PageText]:
    img = Image.open(io.BytesIO(data)).convert("L")
    return [PageText(0, ocr_image(img), "ocr")]
