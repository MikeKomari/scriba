"""Words with positions, re-reading a region, and QR codes.

Boxes are fractions of the page (0..1, origin top-left), so the review UI can
highlight them on a page image of any size.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import pdfplumber
import pytesseract
from PIL import Image
from pyzbar import pyzbar

from scriba.adapters.document.text import OCR_CONFIG, OCR_LANG, OCR_TIMEOUT_S, clean_for_ocr


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self) -> None:
        if not (0 <= self.x0 < self.x1 <= 1 and 0 <= self.y0 < self.y1 <= 1):
            raise ValueError("box must be fractions 0..1 with x0 < x1 and y0 < y1")


@dataclass(frozen=True)
class Word:
    page: int
    text: str
    box: Box
    confidence: float | None  # Tesseract 0..100; None for text-layer words


def _clamp(v: float) -> float:
    return min(max(v, 0.0), 1.0)


def _box(x0: float, y0: float, x1: float, y1: float, w: float, h: float) -> Box | None:
    b = (_clamp(x0 / w), _clamp(y0 / h), _clamp(x1 / w), _clamp(y1 / h))
    return Box(*b) if b[0] < b[2] and b[1] < b[3] else None


def layer_words(pdf: bytes) -> list[Word]:
    out: list[Word] = []
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        for n, page in enumerate(doc.pages):
            w, h = float(page.width), float(page.height)
            for wd in page.extract_words(keep_blank_chars=False):
                box = _box(wd["x0"], wd["top"], wd["x1"], wd["bottom"], w, h)
                if box is not None:
                    out.append(Word(n, str(wd["text"]), box, None))
    return out


def ocr_words(img: Image.Image, page: int) -> list[Word]:
    """Words and boxes from Tesseract. Boxes refer to the deskewed page; on a skewed
    scan a highlight can sit a few pixels off, which is fine for pointing a reviewer."""
    clean = clean_for_ocr(img)
    data = pytesseract.image_to_data(
        clean, lang=OCR_LANG, config=OCR_CONFIG, timeout=OCR_TIMEOUT_S,
        output_type=pytesseract.Output.DICT,
    )  # fmt: skip
    w, h = clean.size
    out: list[Word] = []
    for i, text in enumerate(data["text"]):
        text = str(text).strip()
        conf = float(data["conf"][i])
        if not text or conf < 0:
            continue
        x, y, bw, bh = (float(data[k][i]) for k in ("left", "top", "width", "height"))
        box = _box(x, y, x + bw, y + bh, w, h)
        if box is not None:
            out.append(Word(page, text, box, conf))
    return out


def ocr_region(img: Image.Image, box: Box) -> str:
    """Re-read one region of a page, enlarged, for a field the model wants to check."""
    w, h = img.size
    crop = img.crop((int(box.x0 * w), int(box.y0 * h), int(box.x1 * w), int(box.y1 * h)))
    if crop.width < 8 or crop.height < 8:
        return ""
    crop = crop.resize((crop.width * 2, crop.height * 2), Image.Resampling.LANCZOS)
    text: str = pytesseract.image_to_string(
        clean_for_ocr(crop), lang=OCR_LANG, config=OCR_CONFIG, timeout=OCR_TIMEOUT_S
    )
    return text.strip()


def decode_qr(img: Image.Image) -> list[str]:
    """Payloads of every QR code on the page, top to bottom."""
    found = pyzbar.decode(img.convert("L"), symbols=[pyzbar.ZBarSymbol.QRCODE])
    found.sort(key=lambda s: (s.rect.top, s.rect.left))
    return [s.data.decode("utf-8", errors="replace") for s in found]
