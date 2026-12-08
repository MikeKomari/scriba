# Scriba v1: final report

Date: 2026-12-08. Covers Phases 0 to 5 of the [release plan](PRD.md#release-plan). Every number below comes from a run with its command next to it; anything not yet measured is `TBD`.

## Summary

Scriba v1 is built end to end: upload in the browser, OCR and extraction, code validation, evidence-based confidence, routing by code, review beside the page image, CSV/JSON export, signed webhook, Catena audit events, dashboard, demo mode, Docker Compose and CI with an evaluation gate.

One thing is missing: **no model run has happened yet**, because there is no Nous Portal key. Until a key is added, Scriba runs in the mode chosen in [ADR 0012](adr/0012-baseline-fallback-without-model-access.md): OCR + rules read the fields and every document goes to review. So the core claim (auto-approved fields meet the accuracy target) is still unmeasured.

## Acceptance criteria (PRD)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | `make up && make demo` runs end to end on a clean machine | Met here, with one caveat | Stack started with the committed `docker-compose.yml`; `make demo` uploaded 12 invoices, all reached `in_review` in 27 s. Caveat: this sandbox blocks direct registry access from build containers, so the images were built from scratch copies of the Dockerfiles with a proxy CA and host network added; nothing else differed. A plain `make up` on an ordinary machine has not been run. |
| 2 | `reports/evaluation.md` compares all three approaches; synthetic and real separate | Partly met | Baseline measured (below). Approaches 2 and 3: `TBD`, need the model key. |
| 3 | Auto-approved fields meet the target accuracy, or the report says by how much they miss | `TBD` | Needs model runs and `make calibrate`. |
| 4 | All prompt-injection cases handled safely | Met for what can run without a model | Scanner flags every text-layer injection document and no clean one (below). An injection flag always routes to review (tests in `tests/test_confidence.py` and `tests/test_api.py`). Model behaviour on injected documents: `TBD`. |
| 5 | First-time user goes from upload to export in the browser; a correction becomes a test case | Met | Browser walk-through (Playwright) against a local API, worker and UI: sign in, upload 3 invoices, open the queue, review beside the page image with highlighting, approve with a reason, download the CSV. Corrections export as a Mensura suite (`GET /v1/corrections/mensura`, `tests/test_api.py::test_review_correct_and_approve_records_corrections`). |
| 6 | All tests and linters pass in CI | Met | All three CI jobs passed on `34c324c`. See [CI](#ci). |

## Measured results

### Extraction (approach 1, OCR + rules baseline)

From `make evaluate` on 2026-12-08, test splits ([README](../README.md#results)):

| Dataset | Field accuracy | All fields right | Amount accuracy |
|---|---|---|---|
| Synthetic invoices (170) | 84.2% | 11.8% | – |
| Real CORD receipts (100) | – | – | 20.1% |

Approach 2 (model, single pass) and approach 3 (full agent): `TBD`. Straight-through rate and accuracy of `high` fields: `TBD`.

### Injection scanner

Same run, no model involved: 6 of 6 injection documents with a PDF text layer flagged; 2 of 2 scanned documents with visible injected wording flagged; 0 false flags on 148 clean documents. The other 14 scanned injection documents carried hidden text, which does not survive scanning, so neither OCR nor a model would see it.

### Evaluation gate

`make gate` (synthetic test split, seed 42, baseline):

```
PASS baseline/synthetic/test: field accuracy 84.2% (2576/3060) >= 80%
PASS baseline/synthetic/test: injection documents with a text layer flagged 100.0% (6/6) >= 100%
PASS baseline/synthetic/test: false flags on clean documents 0 <= 0
```

Run time about 100 s on 4 cores (26 s to build the data, 70 s to evaluate). In CI (GitHub runner, Ubuntu's Tesseract) the same gate gave 84.0% (2569/3060), 6/6 and 0: the data is byte-identical, so the 0.2-point gap comes from the OCR engine version. The 80% floor leaves room for that.

### Tests

`make check`: 401 Python tests passed (unit, contract, and integration against PostgreSQL with a fake model), ruff and mypy strict clean; UI typecheck clean and 4 UI unit tests passed.

### Demo

`make demo` against the Compose stack, model off: 12 synthetic invoices uploaded and processed in 27 s, all `in_review` with reason `model_unavailable`. The review screen loaded the page image with 276 OCR word boxes for highlighting.

## CI

`.github/workflows/ci.yml` runs three jobs on every push: `python` (lint, types, tests with a PostgreSQL service), `evaluate` (`make gate`) and `ui` (typecheck, tests, production build). Runs that passed: the backend commit `7a98b35`, the UI commit `b6435ac` and the Phase 5 commit `34c324c` (all three jobs; 401 Python tests; gate as above).

## Bugs found while building

The integration tests and the browser walk-through found these, all fixed:

- FastAPI could not resolve the database dependency, so every request failed with 400 (postponed annotations hid a type defined inside `create_app`).
- A log field named `created` clashed with Python's log record and crashed uploads.
- The account number leaked in the trace through the model's raw reply text. It is now masked in all trace text and OCR words unless revealed.
- The upload list lost files when several were dropped at once.
- `make up` crashed the API: empty optional values copied from `.env.example` failed validation. Empty values now mean "not set".

## Accepted risks

- Accepting that every document goes to review while there is no model key, because the alternative (auto-approving OCR + rules output) breaks the one hard rule ([ADR 0012](adr/0012-baseline-fallback-without-model-access.md)).
- Accepting no login lockout, because v1 has one local user; a failed sign-in waits 0.8 s.
- Accepting a database command (in the [runbook](runbook.md#webhook-failing)) instead of a button to re-send dead webhooks, because they are rare in single-user v1.
- Accepting a 1.8 GB API/worker image, because v1 runs on one machine.
- Accepting no alerting and no latency histogram in v1; failures show on the dashboard, in `/metrics` and in logs ([failure modes](failure-modes.md#gaps-no-detection-yet)).

## To finish after the model key is added

1. Put the key in `.env` as `MODEL_API_KEY` (never commit it) and run `make up`.
2. Run `make evaluate`, then `make calibrate`; adjust `config/confidence.yaml` if calibration says so.
3. Fill in every `TBD` above and in the README results table, with the commands.
4. Add the model rules to the CI gate only if CI is given a key; until then the gate covers the baseline and the scanner.

## Follow-ups (not in v1)

- Slimmer API/worker image (move pyarrow, which only the CORD dataset loader for the evaluation uses, to an optional dependency group).
- Button to re-send dead webhook events.
- Alerting on queue age, dead deliveries and model errors.
