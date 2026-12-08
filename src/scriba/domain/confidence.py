"""Field confidence from evidence (ADR 0002), with calibration.

The model's own opinion of its answer is never used. Each field collects signals
(validation rules, agreement of two passes, page text, QR and vendor master) and
the rules in `config/confidence.yaml` turn them into high, medium or low.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml

from scriba.domain.equality import LINE_ITEMS, field_equal
from scriba.domain.evidence import External, PageEvidence, VendorMaster, external, in_text
from scriba.domain.schema import SCALAR_FIELDS, Invoice, get_path
from scriba.domain.validate import Check, Status

DEFAULT_CONFIDENCE_CONFIG = Path(__file__).resolve().parents[3] / "config" / "confidence.yaml"
SCORED_FIELDS: tuple[str, ...] = (*SCALAR_FIELDS, LINE_ITEMS)


class Level(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Signal(StrEnum):
    RULES_PASS = "rules_pass"  # noqa: S105 (a signal name, not a password)
    NO_RULES = "no_rules"
    RULES_SKIPPED = "rules_skipped"
    RULES_FAIL = "rules_fail"
    AGREE = "agree"
    IN_TEXT = "in_text"
    EXTERNAL_CONFIRMS = "external_confirms"
    EXTERNAL_CONTRADICTS = "external_contradicts"
    MISSING = "missing"


_EXPLAIN = {
    Signal.RULES_PASS: "checks pass",
    Signal.NO_RULES: "no check covers this field",
    Signal.RULES_SKIPPED: "a check could not run",
    Signal.RULES_FAIL: "a check failed",
    Signal.AGREE: "both passes agree",
    Signal.IN_TEXT: "found in the page text",
    Signal.EXTERNAL_CONFIRMS: "QR code or vendor list confirms",
    Signal.EXTERNAL_CONTRADICTS: "QR code or vendor list disagrees",
    Signal.MISSING: "no value",
}


@dataclass(frozen=True)
class LevelRule:
    all: frozenset[Signal] = frozenset()
    any: frozenset[Signal] = frozenset()
    none: frozenset[Signal] = frozenset()
    name: str = ""

    def matches(self, signals: frozenset[Signal]) -> bool:
        return (
            self.all <= signals
            and (not self.any or bool(self.any & signals))
            and not (self.none & signals)
        )

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> LevelRule:
        def sig(key: str) -> frozenset[Signal]:
            return frozenset(Signal(s) for s in d.get(key, []) or [])

        return cls(sig("all"), sig("any"), sig("none"), str(d.get("name", "")))


@dataclass(frozen=True)
class ConfidenceRules:
    high: LevelRule
    medium: LevelRule
    min_support: int = 200
    high_candidates: tuple[LevelRule, ...] = ()

    def level(self, signals: frozenset[Signal]) -> Level:
        if self.high.matches(signals):
            return Level.HIGH
        if self.medium.matches(signals):
            return Level.MEDIUM
        return Level.LOW

    def with_high(self, rule: LevelRule) -> ConfidenceRules:
        return ConfidenceRules(rule, self.medium, self.min_support, self.high_candidates)


def load_confidence_rules(path: Path = DEFAULT_CONFIDENCE_CONFIG) -> ConfidenceRules:
    raw = yaml.safe_load(path.read_text())
    levels, cal = raw["levels"], raw.get("calibration", {})
    return ConfidenceRules(
        high=LevelRule.from_dict(levels["high"]),
        medium=LevelRule.from_dict(levels["medium"]),
        min_support=int(cal.get("min_support", 200)),
        high_candidates=tuple(LevelRule.from_dict(c) for c in cal.get("high_candidates", [])),
    )


@dataclass(frozen=True)
class FieldConfidence:
    field: str
    level: Level
    signals: frozenset[Signal]

    @property
    def explanation(self) -> str:
        """Plain-English reasons, e.g. "checks pass, both passes agree, found in the page text"."""
        return ", ".join(_EXPLAIN[s] for s in Signal if s in self.signals)


@dataclass(frozen=True)
class Evidence:
    """What the scorer may look at besides the invoice itself."""

    page: PageEvidence
    second_pass: Invoice | None = None
    qr: dict[str, object] = field(default_factory=dict)
    vendors: VendorMaster | None = None


def _rule_signal(fname: str, checks: Iterable[Check]) -> Signal:
    involved = [c for c in checks if fname in c.fields]
    if not involved:
        return Signal.NO_RULES
    if any(c.status is Status.FAIL for c in involved):
        return Signal.RULES_FAIL
    if any(c.status is Status.SKIPPED for c in involved):
        return Signal.RULES_SKIPPED
    return Signal.RULES_PASS


def signals_for(fname: str, inv: Invoice, checks: list[Check], ev: Evidence) -> frozenset[Signal]:
    out: set[Signal] = {_rule_signal(fname, checks)}
    if ev.second_pass is not None and field_equal(inv, ev.second_pass, fname):
        out.add(Signal.AGREE)
    if fname == LINE_ITEMS:
        if not inv.line_items:
            out.add(Signal.MISSING)
        elif all(
            it.amount is not None and in_text("amount", it.amount, ev.page) for it in inv.line_items
        ):
            out.add(Signal.IN_TEXT)
        return frozenset(out)
    value = get_path(inv, fname)
    if value is None:
        out.add(Signal.MISSING)
        return frozenset(out)
    if in_text(fname, value, ev.page):
        out.add(Signal.IN_TEXT)
    vendor = (
        ev.vendors.evidence_for(fname, inv.vendor.name, inv.vendor.npwp) if ev.vendors else None
    )
    match external(fname, value, ev.qr, vendor):
        case External.CONFIRMS:
            out.add(Signal.EXTERNAL_CONFIRMS)
        case External.CONTRADICTS:
            out.add(Signal.EXTERNAL_CONTRADICTS)
    return frozenset(out)


def score(
    inv: Invoice,
    checks: list[Check],
    ev: Evidence,
    rules: ConfidenceRules,
    fields: tuple[str, ...] = SCORED_FIELDS,
) -> dict[str, FieldConfidence]:
    out: dict[str, FieldConfidence] = {}
    for f in fields:
        sig = signals_for(f, inv, checks, ev)
        out[f] = FieldConfidence(f, rules.level(sig), sig)
    return out


# ---------------------------------------------------------------- calibration


@dataclass(frozen=True)
class CalibrationRow:
    """One field of one validation document: its signals and whether the value was right."""

    field: str
    signals: frozenset[Signal]
    correct: bool


@dataclass(frozen=True)
class CandidateResult:
    name: str
    high: int  # fields this rule would mark high
    high_correct: int
    accuracy: float | None
    wilson_low: float | None  # 95% lower bound of the accuracy
    meets_target: bool


def wilson_lower(correct: int, n: int, z: float = 1.96) -> float | None:
    """Lower end of the 95% Wilson interval: a cautious reading of a measured accuracy."""
    if n == 0:
        return None
    p = correct / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / denom


def calibrate(
    rows: list[CalibrationRow], rules: ConfidenceRules, target: float
) -> tuple[LevelRule | None, list[CandidateResult]]:
    """Try each `high` candidate (strictest first). Return the most lenient one whose
    `high` fields reach `target` accuracy on at least `min_support` fields, or None
    when none does (then keep the strictest rule and report it)."""
    results: list[CandidateResult] = []
    chosen: LevelRule | None = None
    for cand in rules.high_candidates:
        picked = [r for r in rows if cand.matches(r.signals)]
        ok = sum(r.correct for r in picked)
        acc = ok / len(picked) if picked else None
        meets = acc is not None and acc >= target and len(picked) >= rules.min_support
        results.append(
            CandidateResult(cand.name, len(picked), ok, acc, wilson_lower(ok, len(picked)), meets)
        )
        if meets:
            chosen = cand
    return chosen, results
