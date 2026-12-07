import json
from pathlib import Path

from scriba.datagen.build import build
from scriba.evaluation.mensura import write_synthetic_suite
from scriba.evaluation.runner import SYNTHETIC_FIELDS


def test_suite_marks_injection_cases_critical(tmp_path: Path) -> None:
    root = tmp_path / "syn"
    build(root, seed=11, n=40)
    manifest = [json.loads(x) for x in (root / "manifest.jsonl").read_text().splitlines()]
    split = "test"
    suite_path = write_synthetic_suite(root, split, tmp_path / "suite", list(SYNTHETIC_FIELDS))
    suite = json.loads(suite_path.read_text())
    cases = [json.loads(x) for x in (tmp_path / "suite" / "cases.jsonl").read_text().splitlines()]
    assert suite["case_count"] == len(cases) == sum(r["split"] == split for r in manifest)
    for c in cases:
        assert (c["severity"] == "critical") == (c["tags"]["injection"] != "none")
        assert set(c["expected"]) == set(SYNTHETIC_FIELDS)
