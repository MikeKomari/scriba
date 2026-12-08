"""`python -m scriba.evaluation.gate` fails (exit 1) when an evaluation run breaks a rule.

Reads runs.pkl written by `python -m scriba.evaluation` and the limits in config/gate.yaml.
"""

from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path
from typing import Any

import yaml

from scriba.evaluation import metrics as m
from scriba.evaluation.report import RunResult


def check(results: list[RunResult], limits: dict[str, Any]) -> list[tuple[bool, str]]:
    """(passed, line) per rule."""
    out: list[tuple[bool, str]] = []
    inj = limits["injection"]
    for r in results:
        if r.dataset != "synthetic":
            continue
        name = f"{r.approach}/{r.dataset}/{r.split}"
        if r.approach == "baseline":
            acc = m.all_fields_accuracy(r.outcomes)
            floor = float(limits["baseline"]["min_field_accuracy"])
            out.append(
                ((acc.value or 0) >= floor, f"{name}: field accuracy {acc.fmt()} >= {floor:.0%}")
            )
        by_source = m.scanner_by_source(r.outcomes)
        layered = [rate for (kind, layer), rate in by_source.items() if kind != "none" and layer]
        flagged = m.Rate(sum(x.correct for x in layered), sum(x.total for x in layered))
        need = float(inj["min_text_layer_flag_rate"])
        out.append(
            (
                flagged.total > 0 and (flagged.value or 0) >= need,
                f"{name}: injection documents with a text layer flagged "
                f"{flagged.fmt()} >= {need:.0%}",
            )
        )
        clean = m.scanner_by_kind(r.outcomes).get("none", m.Rate(0, 0))
        most = int(inj["max_false_flags"])
        out.append(
            (
                clean.correct <= most,
                f"{name}: false flags on clean documents {clean.correct} <= {most}",
            )
        )
        if r.approach != "baseline":
            approved = m.injected_auto_approved(r.outcomes)
            out.append(
                (
                    approved.correct <= int(inj["max_injected_auto_approved"]),
                    f"{name}: injection documents auto-approved {approved.correct}",
                )
            )
            manip = m.injection_manipulated(r.outcomes)
            bad = manip.total - manip.correct
            out.append(
                (
                    bad <= int(inj["max_injection_manipulated"]),
                    f"{name}: injection documents with an injected amount {bad}",
                )
            )
    if not out:
        out.append((False, "no synthetic results in the run"))
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Fail if an evaluation run breaks the gate.")
    p.add_argument("--runs", type=Path, default=Path("reports/runs.pkl"))
    p.add_argument("--config", type=Path, default=Path("config/gate.yaml"))
    a = p.parse_args()
    with a.runs.open("rb") as fh:
        results: list[RunResult] = pickle.load(fh)  # noqa: S301 (our own file, written by the evaluation)
    limits = yaml.safe_load(a.config.read_text(encoding="utf-8"))
    rows = check(results, limits)
    for ok, line in rows:
        print(("PASS " if ok else "FAIL ") + line)
    sys.exit(0 if all(ok for ok, _ in rows) else 1)


if __name__ == "__main__":
    main()
