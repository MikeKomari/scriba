"""Process one document end to end (TSD "Processing pipeline", steps 3-8).

injection scan -> pass A -> pass B -> bounded re-check -> QR and vendor evidence
-> confidence -> routing. Every step is traced. Code makes every decision; the
model only proposes field values.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PIL import Image

from scriba.adapters.document.text import PageText
from scriba.adapters.document.words import decode_qr
from scriba.adapters.model.client import ModelError, ModelReply, TextModel
from scriba.application.agent import AgentConfig, RevisionResult, revise
from scriba.application.extract import SYSTEM_PROMPT, SYSTEM_PROMPT_B, extract_single_pass
from scriba.application.tools import DocumentContext, Toolbox
from scriba.application.trace import StepKind, Trace
from scriba.domain.confidence import ConfidenceRules, Evidence, FieldConfidence, score
from scriba.domain.evidence import PageEvidence, VendorMaster, parse_qr
from scriba.domain.injection import Flag, Span, scan
from scriba.domain.routing import Route, route
from scriba.domain.schema import Invoice
from scriba.domain.tax import TaxRules
from scriba.domain.validate import Check, validate


@dataclass(frozen=True)
class DocumentInput:
    pages: list[PageText]
    spans: list[Span]  # empty for scans and images
    page_image: Callable[[int], Image.Image]  # 0-based page number; caller caches


@dataclass(frozen=True)
class PipelineConfig:
    agent: AgentConfig = field(default_factory=AgentConfig)
    second_pass: bool = True


@dataclass
class PipelineResult:
    invoice: Invoice | None
    second_pass: Invoice | None
    checks: list[Check]
    confidence: dict[str, FieldConfidence]
    flags: list[Flag]
    route: Route
    trace: Trace
    revision: RevisionResult | None = None


def _tracer(trace: Trace, name: str) -> Callable[[str, str, ModelReply], None]:
    def record(system: str, user: str, reply: ModelReply) -> None:
        trace.model_call(name, {"system": system, "user": user}, reply)

    return record


def _qr(doc: DocumentInput, trace: Trace) -> dict[str, object]:
    stated: dict[str, object] = {}
    for n in range(len(doc.pages)):
        try:
            with trace.timed() as t:
                payloads = decode_qr(doc.page_image(n))
        except Exception as exc:  # evidence is optional; a failure only means less of it
            trace.add(StepKind.EVIDENCE, f"qr page {n + 1}", error=type(exc).__name__)
            continue
        trace.add(StepKind.EVIDENCE, f"qr page {n + 1}", output=payloads, latency_ms=t["ms"])
        for payload in payloads:
            for k, v in parse_qr(payload).items():
                stated.setdefault(k, v)
    return stated


def process(
    doc: DocumentInput,
    model: TextModel,
    tax_rules: TaxRules,
    confidence_rules: ConfidenceRules,
    vendors: VendorMaster | None = None,
    config: PipelineConfig | None = None,
    second_model: TextModel | None = None,
) -> PipelineResult:
    """Raises `ModelError` only when pass A cannot reach the model: the job is retried."""
    cfg = config or PipelineConfig()
    trace = Trace()

    with trace.timed() as t:
        flags = scan([(p.page, p.text) for p in doc.pages], doc.spans)
    trace.add(StepKind.INJECTION_SCAN, "scan", latency_ms=t["ms"],
              output=[{"kind": f.kind.value, "page": f.page + 1, "reason": f.reason}
                      for f in flags])  # fmt: skip

    a = extract_single_pass(
        doc.pages, model, system=SYSTEM_PROMPT, on_reply=_tracer(trace, "pass A")
    )
    if a.invoice is None:
        r = route(extraction_ok=False, checks=[], confidence={}, flags=flags)
        trace.add(StepKind.ROUTING, "route", output=_route_out(r))
        return PipelineResult(None, None, [], {}, flags, r, trace)

    b_inv: Invoice | None = None
    if cfg.second_pass:
        try:
            b = extract_single_pass(doc.pages, second_model or model, system=SYSTEM_PROMPT_B,
                                    on_reply=_tracer(trace, "pass B"))  # fmt: skip
            b_inv = b.invoice
        except ModelError as exc:  # degrade: without pass B no field can be `high`
            trace.add(StepKind.MODEL_CALL, "pass B", error=str(exc))

    toolbox = Toolbox(DocumentContext(len(doc.pages), doc.page_image), tax_rules, vendors)
    revision = revise(a.invoice, doc.pages, model, toolbox, tax_rules, trace, cfg.agent)
    inv = revision.invoice
    checks = validate(inv, tax_rules)
    trace.add(StepKind.VALIDATION, "final",
              output=[{"rule": c.rule, "status": c.status.value, "message": c.message}
                      for c in checks])  # fmt: skip

    page_ev = PageEvidence.from_text("\n".join(p.text for p in doc.pages))
    evidence = Evidence(page_ev, second_pass=b_inv, qr=_qr(doc, trace), vendors=vendors)
    conf = score(inv, checks, evidence, confidence_rules)
    trace.add(StepKind.CONFIDENCE, "fields",
              output={f: {"level": c.level.value, "why": c.explanation}
                      for f, c in conf.items()})  # fmt: skip

    r = route(extraction_ok=True, checks=checks, confidence=conf, flags=flags)
    trace.add(StepKind.ROUTING, "route", output=_route_out(r))
    return PipelineResult(inv, b_inv, checks, conf, flags, r, trace, revision)


def _route_out(r: Route) -> dict[str, object]:
    return {
        "decision": r.decision.value,
        "reasons": [{"code": x.code.value, "subject": x.subject, "message": x.message}
                    for x in r.reasons],
    }  # fmt: skip
