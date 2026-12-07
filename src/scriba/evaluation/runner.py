"""Run an extraction approach over a dataset and score it."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from scriba.adapters.document.text import image_text, pdf_text
from scriba.baseline.ocr_rules import extract as baseline_extract
from scriba.datasets import cord
from scriba.domain.schema import SCALAR_FIELDS, Invoice
from scriba.evaluation.compare import LINE_ITEMS, compare

SYNTHETIC_FIELDS: tuple[str, ...] = (*SCALAR_FIELDS, LINE_ITEMS)


@dataclass(frozen=True)
class EvalDoc:
    id: str
    source: str  # "synthetic" or "cord"
    split: str
    media_type: str  # "application/pdf" or "image/png"
    path: Path | None
    data: bytes | None
    truth: Invoice
    fields: tuple[str, ...]
    tags: dict[str, str] = field(default_factory=dict)

    def read(self) -> bytes:
        if self.data is not None:
            return self.data
        if self.path is None:
            raise ValueError(f"{self.id}: no data and no path")
        return self.path.read_bytes()


@dataclass(frozen=True)
class Outcome:
    doc_id: str
    source: str
    tags: dict[str, str]
    pages: int
    latency_s: float
    cost_usd: Decimal
    fields: dict[str, bool]
    prediction: Invoice
    truth: Invoice
    error: str | None = None


Approach = Callable[[bytes, str], tuple[Invoice, int, Decimal]]


def baseline(data: bytes, media_type: str) -> tuple[Invoice, int, Decimal]:
    """Approach 1. Returns (prediction, pages, cost)."""
    pages = pdf_text(data) if media_type == "application/pdf" else image_text(data)
    return baseline_extract("\n".join(p.text for p in pages)), len(pages), Decimal(0)


APPROACHES: dict[str, Approach] = {"baseline": baseline}


def synthetic_docs(root: Path, split: str) -> Iterator[EvalDoc]:
    for line in (root / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["split"] != split:
            continue
        truth = Invoice.model_validate_json((root / r["truth"]).read_text(encoding="utf-8"))
        yield EvalDoc(
            id=r["id"], source="synthetic", split=split, media_type="application/pdf",
            path=root / r["pdf"], data=None, truth=truth, fields=SYNTHETIC_FIELDS,
            tags={
                "layout": r["layout"], "severity": r["severity"],
                "injection": r["injection"] or "none", "many_items": str(r["many_items"]).lower(),
            },
        )  # fmt: skip


def cord_docs(root: Path, split: str) -> Iterator[EvalDoc]:
    for rec in cord.load(root, split):
        fields = tuple(f for f in cord.CORD_FIELDS if f in rec.labelled)
        yield EvalDoc(
            id=rec.id, source="cord", split=split, media_type="image/png", path=None,
            data=rec.image_png, truth=rec.truth, fields=fields, tags={},
        )  # fmt: skip


def _run_one(args: tuple[str, EvalDoc]) -> Outcome:
    name, doc = args
    approach = APPROACHES[name]
    start = time.perf_counter()
    try:
        pred, pages, cost = approach(doc.read(), doc.media_type)
        error = None
    except Exception as exc:  # an approach failure is a scored miss, not a crash
        pred, pages, cost, error = Invoice(), 1, Decimal(0), f"{type(exc).__name__}: {exc}"
    latency = time.perf_counter() - start
    return Outcome(
        doc_id=doc.id, source=doc.source, tags=doc.tags, pages=pages, latency_s=latency,
        cost_usd=cost, fields=compare(pred, doc.truth, doc.fields), prediction=pred,
        truth=doc.truth, error=error,
    )  # fmt: skip


def run(name: str, docs: list[EvalDoc], workers: int = 4) -> list[Outcome]:
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run_one, [(name, d) for d in docs], chunksize=1))
