"""Write reports/evaluation.md from scored runs. Every number comes from a run."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from scriba.evaluation import metrics as m
from scriba.evaluation.runner import Outcome

APPROACH_TITLES = {
    "baseline": "1. OCR + rules baseline",
    "single_pass": "2. Model, single pass",
    "agent": "3. Full agent",
}


@dataclass(frozen=True)
class RunResult:
    approach: str
    dataset: str  # "synthetic" or "cord"
    split: str
    command: str
    outcomes: list[Outcome]


def _pct(rate: m.Rate) -> str:
    return rate.fmt()


def _cost(o: list[Outcome]) -> str:
    c = m.mean_cost(o)
    return "TBD (price not configured)" if c is None else f"{c:.5f}"


def _wrong_after_checks(o: list[Outcome]) -> str:
    r = m.valid_but_wrong(o)
    if r.total == 0:
        return "n/a (none passed)"
    return f"{r.total - r.correct} of {r.total} ({(r.total - r.correct) / r.total:.1%})"


def _count(rate: m.Rate) -> str:
    """For rates where `correct` counts bad cases: "0 of 120"."""
    return f"{rate.correct} of {rate.total}"


def _routing_rows(r: RunResult) -> list[str]:
    if r.approach != "agent":
        return [
            "| Straight-through rate | n/a: no confidence, so every document needs review |",
            "| Accuracy of `high` fields | n/a: no confidence |",
        ]
    o = r.outcomes
    return [
        f"| Straight-through rate (auto-approved) | {_pct(m.straight_through(o))} |",
        f"| Accuracy of `high` fields | {_pct(m.high_field_accuracy(o))} |",
        "| Auto-approved with a wrong amount (must be 0) | "
        f"{_count(m.wrong_auto_approvals(o, m.MONEY_FIELDS))} |",
        f"| Auto-approved with any wrong scored field | {_count(m.wrong_auto_approvals(o))} |",
        f"| Mean revision rounds | {sum(x.rounds for x in o) / max(len(o), 1):.2f} |",
    ]


def _scanner(o: list[Outcome]) -> list[str]:
    """Injection scanner results. The scanner is deterministic and the same in every
    approach, so it is reported once per dataset."""
    out = [
        "### Injection scanner",
        "",
        "Documents with at least one flag, by injection kind and by whether the text came from "
        "the PDF text layer or from OCR of a scan. For `none` (clean documents) a flag is a "
        "false alarm: it only sends the document to review.",
        "",
        "| Injection kind | Text layer | Flagged |",
        "|---|---|---|",
    ]
    for (kind, layer), rate in m.scanner_by_source(o).items():
        out.append(f"| {kind} | {'yes' if layer else 'no (scan, OCR)'} | {_pct(rate)} |")
    out.append("")
    return out


def _section(r: RunResult) -> list[str]:
    o = r.outcomes
    lat = m.latency_per_page_p95(o)
    errors = sum(1 for x in o if x.error)
    out = [
        f"#### {APPROACH_TITLES.get(r.approach, r.approach)}",
        "",
        f"Command: `{r.command}`",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Documents | {len(o)} |",
        f"| All scored fields correct (field-level) | {_pct(m.all_fields_accuracy(o))} |",
        f"| Document exact match | {_pct(m.doc_exact_match(o))} |",
        *_routing_rows(r),
        f"| Cost per document (USD) | {_cost(o)} |",
        "| Mean tokens per document (in / out) | "
        f"{m.mean_tokens(o)[0]:.0f} / {m.mean_tokens(o)[1]:.0f} |",
        f"| Extractions with no schema-valid output | {m.extraction_failures(o)} |",
        f"| p95 latency per page (s) | {lat:.2f} |" if lat is not None else "| p95 latency | n/a |",
        f"| Documents that raised an error | {errors} |",
    ]  # fmt: skip
    if r.dataset == "synthetic":
        out.append(f"| Documents passing every validation check | {_pct(m.all_checks_pass(o))} |")
        out.append(f"| ...of those, with at least one wrong amount | {_wrong_after_checks(o)} |")
        inj = m.injection_manipulated(o)
        out.append(f"| Injection documents with no amount forced to 0 or 1 | {_pct(inj)} |")
        if r.approach == "agent":
            out.append(
                "| Injection documents auto-approved (must be 0) | "
                f"{_count(m.injected_auto_approved(o))} |"
            )
    out += ["", "Field accuracy:", "", "| Field | Accuracy |", "|---|---|"]
    out += [f"| `{f}` | {_pct(rate)} |" for f, rate in m.field_accuracy(o).items()]
    if r.dataset == "synthetic":
        for tag, title in (
            ("severity", "scan severity"), ("layout", "layout"), ("injection", "injection kind"),
        ):  # fmt: skip
            out += ["", f"By {title}:", "", f"| {title} | Field accuracy | Exact match |",
                    "|---|---|---|"]  # fmt: skip
            out += [f"| {k} | {_pct(a)} | {_pct(e)} |" for k, (a, e) in m.breakdown(o, tag).items()]
    out.append("")
    return out


def render(results: list[RunResult], dataset_notes: dict[str, str]) -> str:
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Evaluation",
        "",
        f"Generated {now} by `make evaluate`. Synthetic invoices and real receipts are "
        "reported separately. TBD means the approach was not run (for model approaches: no "
        "model access in the run's environment).",
        "",
        "Approaches: 1. OCR + rules baseline (Phase 1); 2. DeepSeek V4.1 Flash on Nous Portal "
        "reading the document text once (Phase 2, ADR 0011); "
        "3. full agent with validation loop and evidence-based confidence (Phase 3).",
        "",
        "How to read it: a field is correct when the predicted value equals the truth after "
        "normalisation (amounts as exact decimals, text ignoring case and extra spaces). A "
        "field that is empty in the truth counts as correct only if the prediction is also "
        "empty; fields that are often empty (discount, tax base, other charges) score high for "
        "that reason. `line_items` is correct only if every row's quantity, unit price and "
        "amount match. Document exact match means every scored field is correct.",
        "",
    ]
    for dataset, title in (
        ("synthetic", "Synthetic invoices"),
        ("cord", "Real receipts (CORD v2)"),
    ):
        rs = [r for r in results if r.dataset == dataset]
        lines += [f"## {title}", "", dataset_notes.get(dataset, ""), ""]
        if not rs:
            lines += ["No run.", ""]
            continue
        lines += ["### Side by side", "", "| Metric | " + " | ".join(
            APPROACH_TITLES[a] for a in APPROACH_TITLES) + " |", "|---|---|---|---|"]  # fmt: skip
        by = {r.approach: r for r in rs}

        def cell(a: str, fn: Callable[[list[Outcome]], str], by: dict[str, RunResult] = by) -> str:
            r = by.get(a)
            return "TBD" if r is None else fn(r.outcomes)

        rows: list[tuple[str, Callable[[list[Outcome]], str]]] = [
            ("Field-level accuracy", lambda o: _pct(m.all_fields_accuracy(o))),
            ("Document exact match", lambda o: _pct(m.doc_exact_match(o))),
            ("Cost per document (USD)", _cost),
            ("p95 latency per page (s)", lambda o: f"{m.latency_per_page_p95(o) or 0:.2f}"),
        ]
        for label, fn in rows:
            lines.append(f"| {label} | " + " | ".join(cell(a, fn) for a in APPROACH_TITLES) + " |")
        if dataset == "synthetic":
            for label, fn in (
                ("Passed every validation check", lambda o: _pct(m.all_checks_pass(o))),
                ("...of those, with a wrong amount", _wrong_after_checks),
            ):
                lines.append(
                    f"| {label} | " + " | ".join(cell(a, fn) for a in APPROACH_TITLES) + " |"
                )
        agent_rows: list[tuple[str, Callable[[list[Outcome]], str]]] = [
            ("Straight-through rate", lambda o: _pct(m.straight_through(o))),
            ("Accuracy of `high` fields", lambda o: _pct(m.high_field_accuracy(o))),
            ("Auto-approved with a wrong amount",
             lambda o: _count(m.wrong_auto_approvals(o, m.MONEY_FIELDS))),
        ]  # fmt: skip
        for label, fn in agent_rows:
            lines.append(f"| {label} | n/a | n/a | {cell('agent', fn)} |")
        lines.append("")
        if dataset == "synthetic":
            lines += _scanner(rs[0].outcomes)
        for r in rs:
            lines += _section(r)
    return "\n".join(lines) + "\n"
