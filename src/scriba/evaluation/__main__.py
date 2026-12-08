"""`python -m scriba.evaluation` writes reports/evaluation.md.

Runs every built approach on the synthetic test split and the CORD test split,
and exports the provisional Mensura suite.
"""

from __future__ import annotations

import argparse
import pickle
import shlex
import sys
from pathlib import Path

from scriba.adapters.model.client import ChatCompletionsModel, ModelError
from scriba.evaluation.mensura import write_synthetic_suite
from scriba.evaluation.report import RunResult, render
from scriba.evaluation.runner import APPROACHES, SYNTHETIC_FIELDS, cord_docs, run, synthetic_docs
from scriba.settings import get_settings


def main() -> None:
    p = argparse.ArgumentParser(description="Evaluate extraction approaches.")
    p.add_argument("--approaches", default=",".join(APPROACHES))
    p.add_argument("--synthetic", type=Path, default=Path("data/synthetic"))
    p.add_argument("--cord", type=Path, default=Path("data/cord"))
    p.add_argument("--split", default="test")
    p.add_argument("--datasets", default="synthetic,cord")
    p.add_argument("--limit", type=int, default=0, help="first N documents per dataset (0 = all)")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", type=Path, default=Path("reports"))
    a = p.parse_args()
    command = "uv run python -m scriba.evaluation " + shlex.join(sys.argv[1:])

    wanted = set(a.datasets.split(","))
    datasets = {
        "synthetic": list(synthetic_docs(a.synthetic, a.split)) if "synthetic" in wanted else [],
        "cord": list(cord_docs(a.cord, a.split)) if "cord" in wanted else [],
    }
    if a.limit:
        datasets = {k: v[: a.limit] for k, v in datasets.items()}

    names = a.approaches.split(",")
    if any(n != "baseline" for n in names):
        s = get_settings()
        try:
            offered = ChatCompletionsModel.from_settings(s).list_models()
        except ModelError as exc:
            print(f"skipping model approaches: {exc}. Report shows TBD for them.", flush=True)
            names = [n for n in names if n == "baseline"]
        else:
            if s.model_name not in offered:
                raise SystemExit(f"model {s.model_name!r} is not offered by {s.model_base_url}")

    results: list[RunResult] = []
    for name in names:
        for ds, docs in datasets.items():
            if not docs:
                continue
            print(f"running {name} on {ds}/{a.split}: {len(docs)} documents", flush=True)
            results.append(RunResult(name, ds, a.split, command, run(name, docs, a.workers)))

    n_syn = len(datasets["synthetic"])
    n_inj = sum(1 for d in datasets["synthetic"] if d.tags.get("injection") != "none")
    notes = {
        "synthetic": (
            f"**Synthetic** documents from `scriba.datagen` (seed 42), `{a.split}` split: "
            f"{n_syn} invoices, {n_inj} of them prompt-injection cases. Exact ground truth. "
            "All 17 scalar fields plus line items are scored. See docs/data.md."
        ),
        "cord": (
            f"**Real** Indonesian receipts from CORD v2 (CC BY 4.0), `{a.split}` split: "
            f"{len(datasets['cord'])} receipts. Only the amounts each receipt labels are scored "
            "(subtotal, discount, tax, service charge, total). See docs/data.md."
        ),
    }
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "evaluation.md").write_text(render(results, notes), encoding="utf-8")
    with (a.out / "runs.pkl").open("wb") as fh:
        pickle.dump(results, fh)
    suite = write_synthetic_suite(a.synthetic, a.split, a.out / "mensura", list(SYNTHETIC_FIELDS))
    print(f"wrote {a.out / 'evaluation.md'} and {suite}")


if __name__ == "__main__":
    main()
