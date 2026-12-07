"""Run an extraction approach over a dataset and score it."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from scriba.adapters.document.text import PageText, image_text, pdf_text
from scriba.adapters.model.client import ChatCompletionsModel, TextModel
from scriba.application.extract import extract_single_pass
from scriba.baseline.ocr_rules import extract as baseline_extract
from scriba.datasets import cord
from scriba.domain.schema import SCALAR_FIELDS, Invoice
from scriba.domain.tax import load_tax_rules
from scriba.domain.validate import validate
from scriba.evaluation.compare import LINE_ITEMS, compare
from scriba.settings import get_settings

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
    cost_usd: Decimal | None  # None = price unknown
    fields: dict[str, bool]
    prediction: Invoice
    truth: Invoice
    error: str | None = None
    checks: dict[str, str] = field(default_factory=dict)  # rule -> pass|fail|skipped
    tokens_in: int = 0
    tokens_out: int = 0
    extraction_failed: bool = False  # no schema-valid output: would go to review as failed


@dataclass(frozen=True)
class ApproachResult:
    invoice: Invoice | None  # None = extraction failed
    pages: int
    cost_usd: Decimal | None
    tokens_in: int = 0
    tokens_out: int = 0


Approach = Callable[[bytes, str], ApproachResult]


def _pages(data: bytes, media_type: str) -> list[PageText]:
    return pdf_text(data) if media_type == "application/pdf" else image_text(data)


def baseline(data: bytes, media_type: str) -> ApproachResult:
    """Approach 1: OCR + rules."""
    pages = _pages(data, media_type)
    return ApproachResult(
        baseline_extract("\n".join(p.text for p in pages)), len(pages), Decimal(0)
    )


_MODEL: TextModel | None = None


def _model() -> TextModel:
    global _MODEL  # one HTTP client per worker process
    if _MODEL is None:
        _MODEL = ChatCompletionsModel.from_settings(get_settings())
    return _MODEL


def single_pass(data: bytes, media_type: str) -> ApproachResult:
    """Approach 2: the model reads the document text once (ADR 0011)."""
    pages = _pages(data, media_type)
    ex = extract_single_pass(pages, _model())
    t_in, t_out = ex.tokens
    return ApproachResult(ex.invoice, len(pages), ex.cost_usd, t_in, t_out)


APPROACHES: dict[str, Approach] = {"baseline": baseline, "single_pass": single_pass}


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
    error = None
    try:
        res = approach(doc.read(), doc.media_type)
    except Exception as exc:  # an approach failure is a scored miss, not a crash
        res = ApproachResult(None, 1, None)
        error = type(exc).__name__  # no message: it could contain document text
    latency = time.perf_counter() - start
    pred = res.invoice or Invoice(currency=None)
    checks = {c.rule: c.status.value for c in validate(pred, load_tax_rules())}
    return Outcome(
        doc_id=doc.id, source=doc.source, tags=doc.tags, pages=res.pages, latency_s=latency,
        cost_usd=res.cost_usd, fields=compare(pred, doc.truth, doc.fields), prediction=pred,
        truth=doc.truth, error=error, checks=checks, tokens_in=res.tokens_in,
        tokens_out=res.tokens_out, extraction_failed=res.invoice is None,
    )  # fmt: skip


def run(name: str, docs: list[EvalDoc], workers: int = 4) -> list[Outcome]:
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run_one, [(name, d) for d in docs], chunksize=1))
