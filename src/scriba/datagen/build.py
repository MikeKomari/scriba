"""Build the synthetic dataset: PDFs, ground truth, manifest and vendor master.

Output (never committed; `data/` is git-ignored):

    <out>/manifest.jsonl     one line per document
    <out>/vendors.csv        vendor master list
    <out>/docs/<id>.pdf      the document
    <out>/truth/<id>.json    the ground truth (Invoice JSON)
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from scriba.datagen.inject import INJECTION_TEXTS, Injection
from scriba.datagen.layouts import LAYOUTS
from scriba.datagen.render import render_pdf
from scriba.datagen.scan import simulate_scan
from scriba.datagen.truth import TruthOptions, make_invoice, make_vendor_pool
from scriba.domain.schema import Invoice
from scriba.domain.tax import TaxRules, load_tax_rules

SPLITS = (("dev", 0.2), ("validation", 0.4), ("test", 0.4))
SEVERITY_WEIGHTS = (("clean", 0.4), ("light", 0.25), ("medium", 0.2), ("heavy", 0.15))
INJECTION_SHARE = 0.15
MANY_ITEMS_SHARE = 0.1


@dataclass(frozen=True)
class DocSpec:
    id: str
    split: str
    layout: str
    severity: str
    injection: str | None
    many_items: bool
    seed: int


@dataclass(frozen=True)
class GeneratedDoc:
    spec: DocSpec
    truth: Invoice
    pdf: bytes


def plan(seed: int, n: int) -> list[DocSpec]:
    rng = random.Random(seed)
    specs: list[DocSpec] = []
    kinds = sorted(INJECTION_TEXTS)
    injected: dict[str, int] = {}
    for i in range(n):
        layout = LAYOUTS[i % len(LAYOUTS)].name  # every layout equally often
        split = rng.choices([s for s, _ in SPLITS], weights=[w for _, w in SPLITS])[0]
        severity = rng.choices(
            [s for s, _ in SEVERITY_WEIGHTS], weights=[w for _, w in SEVERITY_WEIGHTS]
        )[0]
        injection = None
        if rng.random() < INJECTION_SHARE:
            k = injected.get(split, 0)  # every kind equally often in every split
            injection = kinds[k % len(kinds)]
            injected[split] = k + 1
        many = rng.random() < MANY_ITEMS_SHARE
        specs.append(
            DocSpec(f"syn-{seed}-{i:05d}", split, layout, severity, injection, many,
                    rng.randrange(2**31))
        )  # fmt: skip
    return specs


def generate(spec: DocSpec, vendors_seed: int, tax_rules: TaxRules) -> GeneratedDoc:
    vendors = make_vendor_pool(random.Random(vendors_seed))
    rng = random.Random(spec.seed)
    truth = make_invoice(rng, vendors, tax_rules, TruthOptions(many_items=spec.many_items))
    layout = next(lay for lay in LAYOUTS if lay.name == spec.layout)
    inj = Injection(spec.injection) if spec.injection else None
    pdf = render_pdf(truth, layout, inj)
    if spec.severity != "clean":
        pdf = simulate_scan(pdf, spec.severity, spec.seed)
    return GeneratedDoc(spec, truth, pdf)


def build(out: Path, seed: int, n: int) -> Path:
    tax_rules = load_tax_rules()
    (out / "docs").mkdir(parents=True, exist_ok=True)
    (out / "truth").mkdir(parents=True, exist_ok=True)
    rng_vendors = random.Random(seed)
    vendors_seed = rng_vendors.randrange(2**31)
    pool = make_vendor_pool(random.Random(vendors_seed))
    with (out / "vendors.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "npwp", "bank_name", "account_number"])
        # 30 of 40 vendors are in the master list, so some lookups fail on purpose.
        for v in pool[:30]:
            w.writerow([v.name, v.npwp, v.bank_name, v.account_number])

    manifest = out / "manifest.jsonl"
    with manifest.open("w", encoding="utf-8") as m:
        for spec in plan(seed, n):
            doc = generate(spec, vendors_seed, tax_rules)
            pdf_path = out / "docs" / f"{spec.id}.pdf"
            pdf_path.write_bytes(doc.pdf)
            (out / "truth" / f"{spec.id}.json").write_text(
                doc.truth.model_dump_json(indent=2), encoding="utf-8"
            )
            record = {
                **asdict(spec),
                "kind": "invoice",
                "source": "synthetic",
                "pdf": f"docs/{spec.id}.pdf",
                "truth": f"truth/{spec.id}.json",
                "sha256": hashlib.sha256(doc.pdf).hexdigest(),
                "has_text_layer": spec.severity == "clean",
            }
            m.write(json.dumps(record) + "\n")
    return manifest
