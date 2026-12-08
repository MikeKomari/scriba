"""`python -m scriba.evaluation.calibrate` tunes the `high` rule (ADR 0002).

Reads the agent's run on the VALIDATION split (never test), tries each candidate in
config/confidence.yaml and writes reports/calibration.md. It does not edit the
config: a change to `levels.high` is made by hand and reviewed, then the test split
is evaluated once with it.
"""

from __future__ import annotations

import argparse
import pickle
import shlex
import sys
from datetime import UTC, datetime
from pathlib import Path

from scriba.domain.confidence import CandidateResult, LevelRule, calibrate, load_confidence_rules
from scriba.evaluation.metrics import calibration_rows
from scriba.evaluation.report import RunResult
from scriba.settings import get_settings


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.2%}"


def render(
    command: str, n_docs: int, n_rows: int, target: float, min_support: int,
    chosen: LevelRule | None, results: list[CandidateResult], current: LevelRule,
) -> str:  # fmt: skip
    lines = [
        "# Confidence calibration",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M UTC}. Command: `{command}`",
        "",
        f"Validation split, synthetic invoices: {n_docs} documents, {n_rows} scored fields. "
        f"Target accuracy of `high` fields: {target:.0%}, with at least {min_support} fields.",
        "",
        "| Candidate `high` rule | Fields marked high | Correct | Accuracy | 95% lower bound "
        "| Meets target |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| `{r.name}` | {r.high} | {r.high_correct} | {_fmt(r.accuracy)} | "
            f"{_fmt(r.wilson_low)} | {'yes' if r.meets_target else 'no'} |"
        )
    lines.append("")
    if chosen is None:
        lines.append(
            "No candidate meets the target. Keep the strictest rule; fewer documents go "
            "straight through until extraction improves."
        )
    elif chosen == current or chosen.name == current.name:
        lines.append(f"Chosen: `{chosen.name}`, the rule already in config/confidence.yaml.")
    else:
        lines.append(
            f"Chosen: `{chosen.name}`. Copy it into `levels.high` in config/confidence.yaml, "
            "then evaluate the test split once."
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description="Calibrate confidence on the validation split.")
    p.add_argument("--runs", type=Path, default=Path("reports/validation/runs.pkl"))
    p.add_argument("--out", type=Path, default=Path("reports/calibration.md"))
    a = p.parse_args()
    with a.runs.open("rb") as fh:
        runs: list[RunResult] = pickle.load(fh)  # noqa: S301 (our own file, written by make)
    agent = [r for r in runs if r.approach == "agent" and r.dataset == "synthetic"]
    if not agent or any(r.split != "validation" for r in agent):
        raise SystemExit("need an agent run on the synthetic validation split")
    outcomes = [o for r in agent for o in r.outcomes]
    rows = calibration_rows(outcomes)
    rules = load_confidence_rules()
    target = get_settings().confidence_target_accuracy
    chosen, results = calibrate(rows, rules, target)
    command = "uv run python -m scriba.evaluation.calibrate " + shlex.join(sys.argv[1:])
    text = render(command, len(outcomes), len(rows), target, rules.min_support, chosen, results,
                  rules.high)  # fmt: skip
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
