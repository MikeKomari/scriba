"""Trace of every step (ADR 0007): model calls, tool calls, checks, revisions, routing.

Traces may hold document content (prompts, replies, tool outputs). They are stored
like documents (PostgreSQL in Phase 4) and are never written to application logs.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any

from scriba.adapters.model.client import ModelReply


class StepKind(StrEnum):
    INJECTION_SCAN = "injection_scan"
    MODEL_CALL = "model_call"
    TOOL_CALL = "tool_call"
    VALIDATION = "validation"
    REVISION = "revision"
    EVIDENCE = "evidence"
    CONFIDENCE = "confidence"
    ROUTING = "routing"


@dataclass(frozen=True)
class TraceStep:
    seq: int
    kind: StepKind
    name: str
    input: Any = None
    output: Any = None
    error: str | None = None
    latency_ms: int = 0
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: Decimal | None = None


@dataclass
class Trace:
    steps: list[TraceStep] = field(default_factory=list)

    def add(self, kind: StepKind, name: str, **kw: Any) -> TraceStep:
        step = TraceStep(len(self.steps) + 1, kind, name, **kw)
        self.steps.append(step)
        return step

    def model_call(self, name: str, prompt: dict[str, str], reply: ModelReply) -> TraceStep:
        return self.add(
            StepKind.MODEL_CALL, name, input=prompt, output=reply.text,
            latency_ms=round(reply.latency_s * 1000), model=reply.model,
            tokens_in=reply.tokens_in, tokens_out=reply.tokens_out, cost_usd=reply.cost_usd,
        )  # fmt: skip

    @contextmanager
    def timed(self) -> Iterator[dict[str, int]]:
        """`with trace.timed() as t: ...; trace.add(..., latency_ms=t["ms"])`"""
        box = {"ms": 0}
        start = time.perf_counter()
        try:
            yield box
        finally:
            box["ms"] = round((time.perf_counter() - start) * 1000)

    def of_kind(self, kind: StepKind) -> list[TraceStep]:
        return [s for s in self.steps if s.kind is kind]

    @property
    def tokens(self) -> tuple[int, int]:
        return sum(s.tokens_in for s in self.steps), sum(s.tokens_out for s in self.steps)

    @property
    def cost_usd(self) -> Decimal | None:
        """Total model cost; None if any model call's price is unknown."""
        costs = [s.cost_usd for s in self.of_kind(StepKind.MODEL_CALL)]
        if any(c is None for c in costs):
            return None
        return sum((c for c in costs if c is not None), Decimal(0))
