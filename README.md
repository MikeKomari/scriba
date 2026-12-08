# Scriba

Scriba (Latin for *scribe, clerk*) turns invoice PDFs and scans into checked, structured data, so an operations team stops retyping invoices into their ERP by hand. A language model reads each invoice's text, code checks the numbers, and only invoices Scriba can vouch for skip human review. Its one hard rule: **never auto-approve a wrong number.**

> **Privacy:** the text of each document (from the PDF or from OCR), including bank account numbers, is sent to an external model API: DeepSeek V4.1 Flash on Nous Portal ([ADR 0011](docs/adr/0011-deepseek-on-nous-portal-reading-ocr-text.md)). Page images stay inside Scriba. Do not upload documents you are not allowed to share with that provider. Logs never contain document content or account numbers.

## Architecture at a glance

```mermaid
flowchart LR
    uploader([Uploader]) -- "uploads PDFs and scans (browser)" --> scriba
    reviewer([Reviewer]) -- "checks and corrects queued invoices (browser)" --> scriba
    scriba["Scriba<br/>(invoice extraction with human review)"]
    scriba -- "document text + schema (HTTPS/JSON)" --> model{{"Model API<br/>(DeepSeek V4.1 Flash on Nous Portal)"}}
    model -- "schema-shaped JSON" --> scriba
    scriba -- "approved invoices (signed webhook)" --> erp["ERP"]
    erp -- "pulls exports CSV/JSON (optional)" --> scriba
    scriba -. "audit events (best effort)" .-> catena["Catena Audit (optional)"]
```

Legend: hexagon = external service that receives document text; dotted line = optional, never blocks processing. Detailed PlantUML versions are in [docs/architecture](docs/architecture/).

How a document flows: **upload → text layer or OCR → the model fills a fixed schema → code validates (totals, dates, tax) → the model re-checks only the failing fields with read-only tools, twice at most → each field gets a confidence built from evidence → code routes: auto-approve or review queue → export.**

## Quick start

Requires Docker with Compose v2 and `make`.

```bash
make up
```

The first run creates `.env` with a random API token and web password, prints the password, builds the images and starts PostgreSQL, the API, the worker and the web UI. Open http://localhost:3000 and sign in.

```bash
make demo
```

Generates 12 synthetic invoices (never real documents), loads their vendor list and uploads them; they appear in the Review queue in under a minute. Without `MODEL_API_KEY` in `.env` the model is off: fields are read by OCR and rules and every document goes to review ([ADR 0012](docs/adr/0012-baseline-fallback-without-model-access.md)). Add the key and run `make up` again to turn it on.

`make down` stops everything; data stays in Docker volumes.

### Development

Also needs Python 3.12, [uv](https://docs.astral.sh/uv/), Node 22, Tesseract OCR with the Indonesian and English language packs, and the zbar library (on Debian or Ubuntu: `sudo apt-get install tesseract-ocr tesseract-ocr-ind libzbar0`).

```bash
make install
```

```bash
make db-up
```

```bash
make check
```

`make check` runs lint, types and tests for the Python code and the UI. `make gate` runs the evaluation gate CI uses (baseline accuracy floor and injection safety, about 2 minutes). `make evaluate` builds the data and writes `reports/evaluation.md` (about 3.5 minutes on 4 cores for the baseline). `make calibrate` tunes the confidence rules on the validation split (needs model access).

## Docs

| Doc | What it answers |
|---|---|
| [PRD](docs/PRD.md) | What we're building and why |
| [TSD](docs/TSD.md) | How it's built |
| [ADRs](docs/adr/README.md) | Why we chose X over Y |
| [Failure modes](docs/failure-modes.md) | What breaks and what happens then |
| [Runbook](docs/runbook.md) | What to do when it breaks |
| [Data](docs/data.md) | Where test documents come from, licences, tax rules |
| [Final report](docs/final-report.md) | What v1 delivers, what was measured, what is still TBD |

## Status

All five phases are built. `make up && make demo` runs the whole stack in Docker; the API, worker, database, web UI, review, exports, webhook and Catena outbox are tested against PostgreSQL with a fake model. Without a model key Scriba still runs: the OCR + rules baseline extracts and every document goes to review ([ADR 0012](docs/adr/0012-baseline-fallback-without-model-access.md)). Every model run (approaches 2 and 3, and confidence calibration) waits for Nous Portal access.

| Works today | Planned |
|---|---|
| Invoice schema v1 and Indonesian normalisers; PPN rules from config; seeded synthetic invoice generator (8 layouts, scan simulation, prompt-injection documents); CORD v2 receipt loader; OCR + rules baseline; validation rules; model client and single-pass extraction; injection scanner; read-only agent tools; bounded re-check loop; evidence-based confidence and calibration; code routing; step trace; HTTP API per `api/openapi.yaml`; web UI (upload, documents, review beside the page image, dashboard, exports, settings); worker with retries; review with corrections; CSV/JSON exports; signed webhook; `/metrics`; Docker Compose stack, `make up`, `make demo`; CI with an evaluation gate; `make evaluate`, `make calibrate` | Live model runs and calibration (waiting for model access) |

## Results

From `make evaluate` on 2026-12-08 (test splits). Only the baseline has run; the model approaches need Nous Portal access. **Synthetic** means documents generated by Scriba itself; **real** means CORD receipts.

| Approach | Synthetic invoices (170): field accuracy | Synthetic: all fields right | Real receipts (100): amount accuracy | Straight-through rate |
|---|---|---|---|---|
| 1. OCR + rules baseline | 84.2% | 11.8% | 20.1% | n/a (no confidence) |
| 2. Model, single pass (DeepSeek on Nous Portal) | TBD | TBD | TBD | TBD |
| 3. Full agent | TBD | TBD | TBD | TBD |

Injection scanner, same run (no model involved): it flagged 6 of 6 injection documents with a PDF text layer and 2 of 2 scanned documents with visible injected wording. The other 14 scanned injection documents had hidden text, which does not survive scanning, so neither OCR nor the model sees it. It raised 0 false flags on 148 clean documents.

Full breakdown by field, layout, scan severity and injection kind: `reports/evaluation.md` (generated, not committed).
