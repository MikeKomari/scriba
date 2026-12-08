# Scriba: Technical Specification (v1)

## Overview

Scriba is a web app plus a background worker. A user uploads an invoice; the worker reads the text of each page (from the PDF itself, or by OCR for scans) and has a language model turn it into a fixed JSON structure, checks the numbers with code, lets the model re-read only the fields that failed (twice at most), and scores each field's confidence from evidence. Code, not the model, then decides: approve automatically, or send to a person. Approved invoices leave as CSV/JSON or a signed webhook.

Status today: Phase 3, model-free parts built and tested with a scripted fake model; nothing has run against the live model API yet. Section "Status by component" tracks what is real.

## Scope and non-goals

In scope and out of scope: see [PRD](PRD.md#scope). Non-goals for the design: high availability across machines, multi-tenant isolation, horizontal scale beyond a few workers.

## Architecture

- **L0 context** ([L0-context.puml](architecture/L0-context.puml)): users upload and review in a browser; Scriba sends document text to an external language model (DeepSeek V4.1 Flash on Nous Portal, ADR 0011), pushes approved invoices to the ERP by webhook (or the ERP pulls exports), and optionally logs audit events to Catena.
- **L1 containers** ([L1-containers.puml](architecture/L1-containers.puml)): Next.js web UI → FastAPI API → PostgreSQL (data and job queue) and a local file store; a Python worker claims jobs, runs OCR, QR decoding and the agent loop, calls the model, and delivers outbox events. API and worker are the same Python package started two ways ([ADR 0008](adr/0008-modular-monolith-api-and-worker.md)).

## Components

| Name | Responsibility | Tech | Path (planned) |
|---|---|---|---|
| Domain | Invoice schema, normalisers, validation rules, confidence rules, routing rules. Pure functions, no I/O. | Python, pydantic | `src/scriba/domain/` |
| Application | Processing pipeline, agent loop, review use cases, export building | Python | `src/scriba/application/` |
| Model provider | `TextModel` interface; Nous Portal (OpenAI-compatible) adapter, DeepSeek V4.1 Flash by default (ADR 0011); schema-constrained output | Python | `src/scriba/adapters/model/` |
| Document tools | Render pages (pypdfium2), text layer and character styling (pdfplumber), OCR words and boxes (Tesseract `ind`+`eng`), QR (pyzbar), deskew (OpenCV) | Python | `src/scriba/adapters/document/` |
| Vendor master | The company's vendor list (CSV: name, NPWP, bank, account) used as evidence | Python | `src/scriba/adapters/reference/` |
| Agent tools | `validate`, `ocr_region`, `decode_qr`, `lookup_vendor`, `calc` (safe arithmetic parser, no `eval`). Read-only. | Python | `src/scriba/application/tools/` |
| Persistence | Repositories, job queue, outbox | PostgreSQL | `src/scriba/adapters/db/` |
| File store | Content-addressed files: `storage/<aa>/<sha256>` | Local volume | `src/scriba/adapters/files/` |
| API | HTTP endpoints per `api/openapi.yaml` | FastAPI | `src/scriba/entrypoints/api/` |
| Worker | Claims jobs and outbox events, retries with back-off | Python | `src/scriba/entrypoints/worker/` |
| Web UI | Upload, Documents, Detail + trace viewer, Review, Dashboard, Exports, Settings | Next.js, TypeScript | `ui/` |
| Data generator | Seeded synthetic invoices, layouts, scan simulation, injection documents | Python | `src/scriba/datagen/` |
| Evaluation | Three-approach comparison; writes `reports/evaluation.md` and a provisional Mensura suite (`reports/mensura/`) | Python | `src/scriba/evaluation/` |
| Baseline | Approach 1: OCR + regular expressions | Python | `src/scriba/baseline/` |
| Datasets | CORD v2 receipts loader | Python | `src/scriba/datasets/` |
| Settings | Environment variables, documented in `.env.example` | pydantic-settings | `src/scriba/settings.py` (exists) |

## Data model

See [erd.puml](architecture/erd.puml). Key points:

- `documents.file_sha256` is unique: the hash is the identity of an upload ([ADR 0006](adr/0006-idempotent-ingestion-by-hash.md)).
- `extractions` keeps every extraction version; one is `is_current`. Data is stored as JSON with `schema_version`.
- `trace_steps` holds model and tool inputs/outputs, tokens, cost and latency ([ADR 0007](adr/0007-trace-every-agent-step.md)).
- `corrections` is the labelled data from reviews, exportable as Mensura test cases.
- `outbox_events` + `webhook_deliveries` hold webhook and Catena events and every delivery attempt ([ADR 0009](adr/0009-outbox-for-webhook-and-audit.md)).
- `usage_daily` counts uploads and model spend per day for demo-mode caps.
- Money is stored as exact decimals (`numeric` in SQL, `Decimal` in Python), never floats.

### Document status

```
processing ──► auto_approved ──────────────► exported
     │                                         ▲
     ├──► in_review ──► approved (by human) ───┘
     └──► failed ─────► approved (by human) ───┘
```

`exported` is set when a webhook delivery succeeds or the document is included in an export download. Failed documents go to the review queue and are never exported unless a person approves them.

### Invoice schema (`schema_version: 1`)

Vendor (name, NPWP, address), buyer name, invoice number, invoice date, due date, currency (default IDR), line items (description, quantity, unit price, amount), subtotal, discount, tax (rate, tax base "DPP", amount), other charges (stamp duty, service charge, rounding), total, payment (bank name, account number: sensitive). Every field can be `null` with a reason (`not_present`, `unreadable`, `conflict`) recorded in `null_reasons`. Defined in `src/scriba/domain/schema.py`; unknown keys are rejected. Total rule: subtotal − discount + tax + other charges = total.

Tax rules (PPN, Indonesian VAT) come from `config/tax.yaml`, not code; rates, tax base rules and sources are in [data.md](data.md#tax-rules-ppn).

## API contract

Contract-first: `api/openapi.yaml` (OpenAPI 3.1, errors as `application/problem+json`) is written and committed before any handler (Phase 4). Planned endpoints:

| Method and path | Purpose |
|---|---|
| `POST /v1/documents` | Upload PDF or image. Same file → same document (200); new → 201. |
| `GET /v1/documents` | List with status, search, filters, cursor pagination |
| `GET /v1/documents/{id}` | Status, fields, confidence, validation, OCR word boxes, trace. Account number masked unless `reveal` is requested (audited). |
| `GET /v1/review-queue` | Waiting documents, oldest first, with reasons |
| `POST /v1/documents/{id}/review` | Approve, or correct and approve. Uses `expected_version` (optimistic locking). Corrected data is re-validated; a failing check needs an `override_reason`. |
| `GET /v1/stats` | Dashboard numbers for a date range |
| `PUT /v1/vendors` | Replace vendor master list (CSV) |
| `GET /v1/exports?since=…&format=csv\|json` | Approved invoices in the ERP-ready format |
| `GET /v1/webhook-deliveries` | Delivery log |
| `GET /healthz`, `GET /readyz`, `GET /metrics` | Liveness, readiness (DB reachable), Prometheus metrics |

## Key flows

- **Upload to export:** [seq-upload-to-export.puml](architecture/seq-upload-to-export.puml)
- **Review:** [seq-review.puml](architecture/seq-review.puml)

### Processing pipeline (worker)

1. Claim a job: `SELECT … FROM jobs WHERE state='queued' AND run_after <= now() ORDER BY run_after FOR UPDATE SKIP LOCKED LIMIT 1` ([ADR 0005](adr/0005-postgres-job-queue.md)).
2. Render pages; read the PDF text layer if present; OCR every page (words and boxes); decode QR codes.
3. **Injection scan** (code, `domain/injection.py`): flag wording aimed at an AI or at approval (English and Indonesian), and text that is smaller than 4 pt, the same colour as what is behind it, or outside the page. The hidden-text checks need a PDF text layer; on scans only wording can be checked, and hidden text does not survive scanning, so OCR (and therefore the model) never sees it. A flag only routes to review. Flag reasons never quote the document.
4. **Extract**, pass A and pass B. Pass B uses a different prompt (`SYSTEM_PROMPT_B`: totals first, then header, items, payment) and optionally a different model. Document text is placed in delimited data sections; prompts say it is data, not instructions. Output must parse against the schema, else the attempt fails. If pass A cannot reach the model, the error goes up and the job is retried. If pass B fails, processing continues without it; no field can then be `high`, so the document goes to review.
5. **Validate** (code): the rules in PRD R-03.
6. **Re-check** while validation fails, at most 2 rounds, each with a tool-call cap (default 6) ([ADR 0003](adr/0003-bounded-agent-loop.md), `application/agent.py`). The model replies with one JSON object: either `{"tool_calls": [...]}` or `{"invoice": {...}}`; this works with any chat model and needs no provider tool-calling feature. Tool errors are returned to the model as results. Code keeps control of the outcome:
   - only fields named in a failing check may change; any other change in the reply is ignored;
   - a reply that does not parse against the schema changes nothing;
   - a revision that makes more checks fail is rejected and the previous values are kept.
7. **Confidence** per field from the four evidence signals ([ADR 0002](adr/0002-evidence-based-confidence.md), `domain/confidence.py`, rules in `config/confidence.yaml`). Starting rule, tuned by `make calibrate` on the validation split:
   - `high`: no rule involving the field fails or is skipped, both passes agree, the value is found in the page text or confirmed by the QR code or vendor master, and nothing contradicts it.
   - `medium`: no rule involving the field fails, one of (agreement, page text, QR/vendor confirmation) holds, nothing contradicts it.
   - `low`: anything else, including a missing value, a failed rule, or a QR code or vendor master stating a different value.
   A value never confirms itself: the vendor master is looked up by NPWP to confirm the name and by name to confirm the NPWP. `make calibrate` reports the accuracy and 95% lower bound of each candidate `high` rule and picks the most lenient one that reaches `CONFIDENCE_TARGET_ACCURACY`; the config is then changed by hand.
8. **Route** (code, [ADR 0004](adr/0004-routing-by-code-untrusted-documents.md), `domain/routing.py`): auto-approve only if extraction succeeded, every required field is `high`, every check passes, no injection flag is raised, and no field (required or not) is contradicted by the QR code or vendor master. The last rule catches a changed bank account. A skipped check is not a pass. Otherwise `in_review` with the reasons (failed or skipped check, field below `high` with its evidence, contradiction, injection flag). Accepting that invoices without an NPWP or without line items always go to review because the checks that would vouch for them cannot run.
9. Write the result, trace and (if approved) an outbox event in one transaction.

Failures: a model or API error is retried with exponential back-off up to `WORKER_MAX_ATTEMPTS` (default 3). After that the document is `failed` with a reason and placed in the review queue.

### Export format (ERP-ready)

CSV: one row per line item, invoice-level fields repeated, amounts as plain decimals with `.` as separator, dates as `YYYY-MM-DD`, currency as ISO 4217. JSON: one object per invoice in the schema. The column list is fixed in the OpenAPI contract (Phase 4).

## Non-functional requirements

| Item | Target | How it is measured |
|---|---|---|
| Accuracy of auto-approved fields | ≥ 99% (configurable) | Evaluation test set |
| Prompt-injection cases handled safely | 100% | Evaluation, `critical` cases |
| p95 latency per page | OPEN QUESTION: measure in Phase 2 from trace latencies | `trace_steps.latency_ms` |
| Cost per document | OPEN QUESTION: measure in Phase 2 from tokens × provider price | `trace_steps.cost_usd` |
| Throughput | 1,000 documents a day (default); measure docs/minute per worker | worker metrics |
| Availability | Single machine, best effort. Uploads keep working when the model API is down (jobs wait and retry). | `/readyz` |
| Upload limit | 20 MB and 50 pages per file | API validation |

## Security

- **Untrusted documents** ([ADR 0004](adr/0004-routing-by-code-untrusted-documents.md)): document text is data; the model has read-only tools and no say in routing; output is schema-checked.
- **Uploads:** type checked by content (magic bytes), size and page limits, files never executed; PDFs rendered, not interpreted beyond pypdfium2/pdfplumber.
- **Access:** single local user. The UI asks for `ADMIN_PASSWORD` and sets an HTTP-only, signed session cookie; the UI server calls the API with `API_TOKEN`. Secrets come from environment variables and are never logged (`SecretStr`).
- **Sensitive data:** account numbers are masked in API responses and UI unless revealed; reveals are audited. Application logs carry IDs, statuses, durations and counts only, never document content or account numbers. Traces contain document content and are stored only in PostgreSQL.
- **External processing:** document text (including account numbers) is sent to the model provider; page images are not. The README says so. Demo mode blocks real personal data by capping uploads and showing a warning.
- **Webhook:** HMAC-SHA256 signature over the body with `WEBHOOK_SECRET`, timestamp header, stable event ID.
- **Arithmetic tool:** `calc` uses a small parser for numbers and `+ - * / ( )`; no `eval`, no exponent, at most 200 characters and 20 nested brackets.
- **Vendor lookup tool:** `lookup_vendor` returns only whether a vendor is known, its name and its NPWP. It never returns bank or account details, so the model cannot copy a known account over the one printed; a changed bank account shows up as a vendor-master contradiction and sends the invoice to review.

## Observability

Planned (none exists yet):
- Structured JSON logs with document ID and job ID; content-free.
- `/metrics` (Prometheus): jobs claimed/succeeded/failed, queue depth and oldest age, model call latency and errors, tokens and cost, outbox pending and dead, routing outcome counts.
- `/healthz` (process up) and `/readyz` (database reachable, storage writable).
- No alerting in v1; the dashboard shows queue size and failures. Gap noted in [failure modes](failure-modes.md).

## Deployment and environments

- Local and demo: Docker Compose with `db`, `api`, `worker`, `ui` (today `docker-compose.yml` has `db` only). One image for API and worker.
- Commands: `make install`, `make check`, `make db-up`, `make data`, `make evaluate`, `make calibrate` exist now; `make up` and `make demo` are placeholders that exit with a message until Phase 5.
- CI: GitHub Actions `.github/workflows/ci.yml` runs lint, typecheck and tests (exists). Evaluation gate added in Phase 5.

## Rollback

Container images are tagged per commit; roll back by redeploying the previous tag (see [runbook](runbook.md#roll-back)). Database migrations are additive in v1 (no column drops) so the previous version runs against the newer schema. Data written by a bad version (wrong extractions) is re-processed by re-queuing affected documents; human approvals are never overwritten.

## Decisions

See the [ADR index](adr/README.md).

## Status by component

| Component | Status |
|---|---|
| Settings and env vars | Built (`src/scriba/settings.py`, `.env.example`, tests) |
| Lint, typecheck, test, CI | Built (`Makefile`, `.github/workflows/ci.yml`) |
| PostgreSQL in Compose | Built (`docker-compose.yml`, `db` only) |
| Invoice schema v1, normalisers, PPN rules | Built (`src/scriba/domain/`, `config/tax.yaml`) |
| Synthetic generator | Built (`src/scriba/datagen/`) |
| CORD receipt loader | Built (`src/scriba/datasets/cord.py`) |
| OCR text extraction (text layer, Tesseract with denoise and deskew) | Built (`src/scriba/adapters/document/text.py`) |
| OCR + rules baseline | Built (`src/scriba/baseline/`) |
| Evaluation and provisional Mensura suite | Built (`src/scriba/evaluation/`, `make evaluate`) |
| Validation rules | Built (`src/scriba/domain/validate.py`) |
| Model client (Nous Portal, OpenAI-compatible) and single-pass extraction | Built (`src/scriba/adapters/model/`, `src/scriba/application/extract.py`); not yet run against the live API |
| Injection scanner | Built (`src/scriba/domain/injection.py`, `src/scriba/adapters/document/spans.py`); measured in `reports/evaluation.md` |
| OCR word boxes, region re-read, QR decoding | Built (`src/scriba/adapters/document/words.py`) |
| Agent tools | Built (`src/scriba/application/tools/`) |
| Evidence, confidence, calibration, routing | Built (`src/scriba/domain/`, `config/confidence.yaml`, `make calibrate`); not calibrated yet (needs model runs) |
| Bounded re-check loop, trace recorder, pipeline | Built (`src/scriba/application/agent.py`, `trace.py`, `pipeline.py`); tested with a scripted fake model only. Traces are in memory until the database layer (Phase 4) |
| Everything else (API, worker, database, UI, exports, webhook) | Designed, not built |

## Open questions

1. Second-pass model: choose with Phase 2 numbers. Both passes read the same OCR text, so an OCR misread that both passes copy is found in the page text and agrees: only the validation rules and QR/vendor evidence can catch it. Calibration measures how often this happens; if it does, pass B could read a second OCR of the page. Exact DeepSeek model id and image support: confirm against the live Nous Portal model list.
2. Mensura suite format and Catena event API: both repos are empty; provisional formats until agreed.
