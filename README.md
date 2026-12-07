# Scriba

Scriba (Latin for *scribe, clerk*) turns invoice PDFs and scans into checked, structured data, so an operations team stops retyping invoices into their ERP by hand. A vision model reads each invoice, code checks the numbers, and only invoices Scriba can vouch for skip human review. Its one hard rule: **never auto-approve a wrong number.**

> **Privacy:** page images are sent to an external model API: DeepSeek V4.1 Flash, reached through OpenRouter, which forwards each request to a third-party host that may be outside Indonesia ([ADR 0010](docs/adr/0010-deepseek-via-openrouter.md)). Do not upload documents you are not allowed to share with those providers. Logs never contain document content or account numbers.

## Architecture at a glance

```mermaid
flowchart LR
    uploader([Uploader]) -- "uploads PDFs and scans (browser)" --> scriba
    reviewer([Reviewer]) -- "checks and corrects queued invoices (browser)" --> scriba
    scriba["Scriba<br/>(invoice extraction with human review)"]
    scriba -- "page images + schema (HTTPS/JSON)" --> model{{"Vision model API<br/>(DeepSeek V4.1 Flash via OpenRouter)"}}
    model -- "schema-shaped JSON" --> scriba
    scriba -- "approved invoices (signed webhook)" --> erp["ERP"]
    erp -- "pulls exports CSV/JSON (optional)" --> scriba
    scriba -. "audit events (best effort)" .-> catena["Catena Audit (optional)"]
```

Legend: hexagon = external service that receives document images; dotted line = optional, never blocks processing. Detailed PlantUML versions are in [docs/architecture](docs/architecture/).

How a document flows: **upload → vision model fills a fixed schema → code validates (totals, dates, tax) → the model re-checks only the failing fields with read-only tools, twice at most → each field gets a confidence built from evidence → code routes: auto-approve or review queue → export.**

## Quick start

Requires Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env
```

```bash
make install
```

```bash
make check
```

```bash
make db-up
```

`make up`, `make demo` and `make evaluate` print a message and exit until their phase is built.

## Docs

| Doc | What it answers |
|---|---|
| [PRD](docs/PRD.md) | What we're building and why |
| [TSD](docs/TSD.md) | How it's built |
| [ADRs](docs/adr/README.md) | Why we chose X over Y |
| [Failure modes](docs/failure-modes.md) | What breaks and what happens then |
| [Runbook](docs/runbook.md) | What to do when it breaks |

## Status

Phase 0 of 5: repository skeleton and design docs.

| Works today | Planned |
|---|---|
| Settings from environment variables, lint, typecheck, tests, CI, PostgreSQL in Docker Compose | Schema and normalisers, synthetic data, OCR baseline (Phase 1); vision extraction and validation (Phase 2); agent loop, confidence, routing (Phase 3); API, worker, web UI (Phase 4); demo and delivery (Phase 5) |

## Results

No results yet. Every number will come from `make evaluate`, with synthetic invoices and real receipts reported separately. Until then: TBD.
