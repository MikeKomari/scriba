"""Routing: auto-approve or review. Decided by code only (ADR 0004, PRD R-06).

A document is auto-approved only when nothing at all speaks against it:
extraction succeeded, no injection flag, every validation check passed (a
skipped check is not a pass), every required field is `high`, and no field at
all (required or not) is contradicted by the QR code or the vendor master. The
last rule catches a changed bank account, a classic invoice fraud. Every other
case goes to review with the reasons a reviewer will see.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from scriba.domain.confidence import FieldConfidence, Level, Signal
from scriba.domain.injection import Flag
from scriba.domain.schema import REQUIRED_FIELDS, REQUIRED_WHEN_PRESENT
from scriba.domain.validate import Check, Status


class Decision(StrEnum):
    AUTO_APPROVE = "auto_approve"
    REVIEW = "review"


class ReasonCode(StrEnum):
    EXTRACTION_FAILED = "extraction_failed"
    INJECTION_FLAG = "injection_flag"
    CHECK_FAILED = "check_failed"
    CHECK_SKIPPED = "check_skipped"
    FIELD_NOT_HIGH = "field_not_high"
    EVIDENCE_CONTRADICTION = "evidence_contradiction"
    MODEL_UNAVAILABLE = "model_unavailable"
    POSSIBLE_DUPLICATE = "possible_duplicate"


@dataclass(frozen=True)
class Reason:
    code: ReasonCode
    subject: str  # rule name, field path or flag kind
    message: str


@dataclass(frozen=True)
class Route:
    decision: Decision
    reasons: tuple[Reason, ...]


def route(
    *,
    extraction_ok: bool,
    checks: list[Check],
    confidence: dict[str, FieldConfidence],
    flags: list[Flag],
    required: tuple[str, ...] = REQUIRED_FIELDS,
    required_when_present: tuple[str, ...] = REQUIRED_WHEN_PRESENT,
    forced_reasons: tuple[Reason, ...] = (),
) -> Route:
    """`forced_reasons` always send the document to review (e.g. no model available)."""
    reasons: list[Reason] = list(forced_reasons)
    if not extraction_ok:
        reasons.append(
            Reason(ReasonCode.EXTRACTION_FAILED, "extraction", "no valid extraction was produced")
        )
    for f in flags:
        reasons.append(
            Reason(ReasonCode.INJECTION_FLAG, f.kind.value, f"page {f.page + 1}: {f.reason}")
        )
    if extraction_ok and not checks:
        reasons.append(Reason(ReasonCode.CHECK_SKIPPED, "validation", "no checks were run"))
    for c in checks:
        if c.status is Status.FAIL:
            reasons.append(Reason(ReasonCode.CHECK_FAILED, c.rule, c.message))
        elif c.status is Status.SKIPPED:
            reasons.append(Reason(ReasonCode.CHECK_SKIPPED, c.rule, c.message))
    if extraction_ok:
        for name in required:
            fc = confidence.get(name)
            if fc is None:
                reasons.append(Reason(ReasonCode.FIELD_NOT_HIGH, name, "confidence not scored"))
            elif fc.level is not Level.HIGH:
                reasons.append(
                    Reason(ReasonCode.FIELD_NOT_HIGH, name, f"{fc.level.value}: {fc.explanation}")
                )
        for name in required_when_present:
            fc = confidence.get(name)
            if fc is not None and Signal.MISSING not in fc.signals and fc.level is not Level.HIGH:
                reasons.append(
                    Reason(ReasonCode.FIELD_NOT_HIGH, name, f"{fc.level.value}: {fc.explanation}")
                )
        for name, fc in confidence.items():
            if Signal.EXTERNAL_CONTRADICTS in fc.signals:
                reasons.append(
                    Reason(ReasonCode.EVIDENCE_CONTRADICTION, name,
                           "QR code or vendor list states a different value")
                )  # fmt: skip
    decision = Decision.AUTO_APPROVE if not reasons else Decision.REVIEW
    return Route(decision, tuple(reasons))
