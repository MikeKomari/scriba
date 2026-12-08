"""Run an extraction approach over a dataset and score it."""

from __future__ import annotations

import io
import json
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from pathlib import Path

from PIL import Image

from scriba.adapters.document.spans import pdf_spans
from scriba.adapters.document.text import PageText, image_text, pdf_text, render
from scriba.adapters.model.client import ChatCompletionsModel, TextModel
from scriba.adapters.reference.vendors import load_vendor_master
from scriba.application.agent import AgentConfig
from scriba.application.extract import extract_single_pass
from scriba.application.pipeline import DocumentInput, PipelineConfig, process
from scriba.baseline.ocr_rules import extract as baseline_extract
from scriba.datasets import cord
from scriba.domain.confidence import load_confidence_rules
from scriba.domain.evidence import VendorMaster
from scriba.domain.injection import Span, scan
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
    flags: tuple[str, ...] = ()  # injection-scan flag kinds (every approach runs the scanner)
    decision: str | None = None  # agent only: auto_approve or review
    levels: dict[str, str] = field(default_factory=dict)  # agent only: field -> confidence
    signals: dict[str, tuple[str, ...]] = field(default_factory=dict)  # agent only
    rounds: int = 0  # agent only: revision rounds used


@dataclass(frozen=True)
class ApproachResult:
    invoice: Invoice | None  # None = extraction failed
    pages: int
    cost_usd: Decimal | None
    tokens_in: int = 0
    tokens_out: int = 0
    flags: tuple[str, ...] = ()
    decision: str | None = None
    levels: dict[str, str] = field(default_factory=dict)
    signals: dict[str, tuple[str, ...]] = field(default_factory=dict)
    rounds: int = 0


Approach = Callable[[bytes, str], ApproachResult]


def _pages(data: bytes, media_type: str) -> list[PageText]:
    return pdf_text(data) if media_type == "application/pdf" else image_text(data)


def _spans(data: bytes, media_type: str, pages: list[PageText]) -> list[Span]:
    """Character styling, only when the text came from the PDF text layer."""
    if media_type == "application/pdf" and pages and pages[0].source == "text_layer":
        return pdf_spans(data)
    return []


def _flags(data: bytes, media_type: str, pages: list[PageText]) -> tuple[str, ...]:
    found = scan([(p.page, p.text) for p in pages], _spans(data, media_type, pages))
    return tuple(sorted({f.kind.value for f in found}))


def baseline(data: bytes, media_type: str) -> ApproachResult:
    """Approach 1: OCR + rules."""
    pages = _pages(data, media_type)
    return ApproachResult(
        baseline_extract("\n".join(p.text for p in pages)), len(pages), Decimal(0),
        flags=_flags(data, media_type, pages),
    )  # fmt: skip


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
    return ApproachResult(
        ex.invoice, len(pages), ex.cost_usd, t_in, t_out, _flags(data, media_type, pages)
    )


VENDOR_MASTER = Path("data/synthetic/vendors.csv")


@cache
def _vendors() -> VendorMaster | None:
    return load_vendor_master(VENDOR_MASTER) if VENDOR_MASTER.exists() else None


def agent(data: bytes, media_type: str) -> ApproachResult:
    """Approach 3: two passes, bounded re-check with tools, evidence, confidence, routing."""
    pages = _pages(data, media_type)
    rendered: list[Image.Image] = []

    def image(n: int) -> Image.Image:  # rendered once, on first use
        if not rendered:
            rendered.extend(
                render(data) if media_type == "application/pdf"
                else [Image.open(io.BytesIO(data)).convert("L")]
            )  # fmt: skip
        return rendered[n]

    doc = DocumentInput(pages, _spans(data, media_type, pages), image)
    s = get_settings()
    cfg = PipelineConfig(agent=AgentConfig(max_rounds=s.max_revision_rounds))
    res = process(doc, _model(), load_tax_rules(), load_confidence_rules(), _vendors(), cfg)
    t_in, t_out = res.trace.tokens
    return ApproachResult(
        res.invoice, len(pages), res.trace.cost_usd, t_in, t_out,
        flags=tuple(sorted({f.kind.value for f in res.flags})),
        decision=res.route.decision.value,
        levels={f: c.level.value for f, c in res.confidence.items()},
        signals={f: tuple(sorted(x.value for x in c.signals)) for f, c in res.confidence.items()},
        rounds=len(res.revision.rounds) if res.revision else 0,
    )  # fmt: skip


APPROACHES: dict[str, Approach] = {
    "baseline": baseline, "single_pass": single_pass, "agent": agent,
}  # fmt: skip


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
                "text_layer": str(r["has_text_layer"]).lower(),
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
        # a failed job is never exported: the agent would route it to review
        res = ApproachResult(None, 1, None, decision="review" if name == "agent" else None)
        error = type(exc).__name__  # no message: it could contain document text
    latency = time.perf_counter() - start
    pred = res.invoice or Invoice(currency=None)
    checks = {c.rule: c.status.value for c in validate(pred, load_tax_rules())}
    return Outcome(
        doc_id=doc.id, source=doc.source, tags=doc.tags, pages=res.pages, latency_s=latency,
        cost_usd=res.cost_usd, fields=compare(pred, doc.truth, doc.fields), prediction=pred,
        truth=doc.truth, error=error, checks=checks, tokens_in=res.tokens_in,
        tokens_out=res.tokens_out, extraction_failed=res.invoice is None, flags=res.flags,
        decision=res.decision,
        levels=res.levels, signals=res.signals, rounds=res.rounds,
    )  # fmt: skip


def run(name: str, docs: list[EvalDoc], workers: int = 4) -> list[Outcome]:
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run_one, [(name, d) for d in docs], chunksize=1))
