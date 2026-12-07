"""Scan simulation: turn a clean PDF into an image-only PDF with scan defects."""

from __future__ import annotations

import io
import time
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image


@dataclass(frozen=True)
class Severity:
    name: str
    dpi: int
    max_rotation_deg: float
    blur_sigma: float
    noise_std: float
    jpeg_quality: int
    contrast: float  # 1.0 = unchanged


SEVERITIES: dict[str, Severity] = {
    "light": Severity("light", 200, 0.7, 0.4, 4.0, 85, 0.95),
    "medium": Severity("medium", 150, 2.0, 0.9, 10.0, 60, 0.85),
    # heavy = the worst a person can still read (tuned by eye; harsher has no ground truth)
    "heavy": Severity("heavy", 150, 4.0, 1.0, 14.0, 45, 0.8),
}


def render_pages(pdf: bytes, dpi: int) -> list[Image.Image]:
    doc = pdfium.PdfDocument(pdf)
    try:
        return [page.render(scale=dpi / 72).to_pil().convert("L") for page in doc]
    finally:
        doc.close()


def degrade(img: Image.Image, sev: Severity, rng: np.random.Generator) -> Image.Image:
    a: np.ndarray[Any, np.dtype[Any]] = np.asarray(img, dtype=np.float32)
    h, w = a.shape
    angle = float(rng.uniform(-sev.max_rotation_deg, sev.max_rotation_deg))
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    a = cv2.warpAffine(a, m, (w, h), borderValue=255.0, flags=cv2.INTER_LINEAR)
    if sev.blur_sigma > 0:
        a = cv2.GaussianBlur(a, (0, 0), sev.blur_sigma)
    a = 128 + (a - 128) * sev.contrast + 10 * (1 - sev.contrast)
    a = a + rng.normal(0, sev.noise_std, a.shape).astype(np.float32)
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), mode="L")
    jpeg = io.BytesIO()
    out.save(jpeg, format="JPEG", quality=sev.jpeg_quality)
    jpeg.seek(0)
    return Image.open(jpeg).convert("L")


def to_image_pdf(images: list[Image.Image], dpi: int) -> bytes:
    buf = io.BytesIO()
    first, *rest = images
    fixed = time.gmtime(946684800)  # 2000-01-01, not wall-clock time: same input, same bytes
    first.save(
        buf, format="PDF", save_all=True, append_images=rest, resolution=float(dpi),
        creationDate=fixed, modDate=fixed,
    )  # fmt: skip
    return buf.getvalue()


def simulate_scan(pdf: bytes, severity: str, seed: int) -> bytes:
    """Clean PDF in, image-only PDF out. Deterministic for a given seed."""
    sev = SEVERITIES[severity]
    rng = np.random.default_rng(seed)
    pages = [degrade(p, sev, rng) for p in render_pages(pdf, sev.dpi)]
    return to_image_pdf(pages, sev.dpi)
