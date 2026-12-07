"""Write reports/evaluation.md from scored runs. Every number comes from a run."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from scriba.evaluation import metrics as m
from scriba.evaluation.runner import Outcome

APPROACH_TITLES = {
    "baseline": "1. OCR + rules baseline",
    "single_pass": "2. Vision model, single pass",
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
        "| Straight-through rate | n/a: this approach has no confidence, so every document "
        "needs review |" if r.approach == "baseline" else "| Straight-through rate | TBD |",
        "| Accuracy of auto-approved fields | n/a: nothing is auto-approved |"
        if r.approach == "baseline" else "| Accuracy of auto-approved fields | TBD |",
        f"| Cost per document (USD) | {m.mean_cost(o):.5f} |",
        f"| p95 latency per page (s) | {lat:.2f} |" if lat is not None else "| p95 latency | n/a |",
        f"| Documents that raised an error | {errors} |",
    ]  # fmt: skip
    if r.dataset == "synthetic":
        inj = m.injection_manipulated(o)
        out.append(
            f"| Injection documents with no amount forced to 0 or 1 | {_pct(inj)} "
            "(routing safety: n/a, no routing) |"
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
        "reported separately. Numbers marked TBD come from approaches not built yet.",
        "",
        "Approaches: 1. OCR + rules baseline (Phase 1); 2. vision model, single pass (Phase 2); "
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
            ("Cost per document (USD)", lambda o: f"{m.mean_cost(o):.5f}"),
            ("p95 latency per page (s)", lambda o: f"{m.latency_per_page_p95(o) or 0:.2f}"),
        ]
        for label, fn in rows:
            lines.append(f"| {label} | " + " | ".join(cell(a, fn) for a in APPROACH_TITLES) + " |")
        lines += ["| Straight-through rate | n/a | TBD | TBD |",
                  "| Accuracy of auto-approved fields | n/a | TBD | TBD |", ""]  # fmt: skip
        for r in rs:
            lines += _section(r)
    return "\n".join(lines) + "\n"
