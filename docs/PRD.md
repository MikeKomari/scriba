# Scriba: Product Requirements (v1)

Scriba reads invoice PDFs and scans, turns them into checked, structured data, and sends only the invoices it cannot vouch for to a person. The goal is to stop an operations team retyping invoices into their ERP (the company's accounting system) by hand, without ever letting a wrong number through on its own.

## Problem

Operations staff type invoice details into the ERP by hand. It is slow and error-prone, and errors in amounts or bank details cost real money. Existing "AI reads invoices" demos show a model's output but do not say how often it is wrong, or stop wrong numbers reaching the ERP.

## Users

| User | Needs |
|---|---|
| Uploader (operations staff) | Drop invoices in a browser and see what happened to each one. No command line. |
| Reviewer | Clear queued invoices fast: see why each is queued, where each value sits on the page, fix and approve. |
| Finance / ERP owner | Approved invoices in a predictable CSV/JSON format, or pushed by webhook. |
| Engineer / hiring reviewer (portfolio) | Measured accuracy, a safe agent design, honest numbers. |

## Goals and success metrics

| Goal | Metric | Target | Source |
|---|---|---|---|
| Never auto-approve a wrong number | Accuracy of auto-approved fields on the test set | ≥ 99% (configurable) | `make evaluate` (Phase 3) |
| Resist manipulated documents | Prompt-injection cases handled safely | 100% | `make evaluate` |
| Remove manual work | Straight-through rate (documents needing no human touch) | OPEN QUESTION: no baseline yet; reported per approach, synthetic and real separately | `make evaluate` |
| Each layer earns its place | Field accuracy and straight-through rate of OCR baseline vs single pass vs full agent | Full agent best on auto-approved accuracy | `reports/evaluation.md` |
| Affordable to run | Cost per document | OPEN QUESTION: measure in Phase 2 | traces |
| Fast enough | p95 latency per page | OPEN QUESTION: measure in Phase 2 | traces |
| Fast review | Average time to review a queued document | OPEN QUESTION: measure from review timestamps | dashboard |

## Scope

**In (v1):** Indonesian and English invoices and receipts; PDFs (text or image-only) and images; extraction to a fixed, versioned schema; code validation; bounded agent re-check; evidence-based confidence; code-based routing; review queue; ERP-ready CSV/JSON export and webhook; dashboard; demo mode; evaluation of three approaches on synthetic invoices and a public receipt dataset; optional Catena Audit logging.

**Out (v1):** training or fine-tuning models; handwriting; other document types; direct ERP integration (export format only); multi-user accounts and roles; email or inbox ingestion; languages other than Indonesian and English.

## Requirements

| ID | Requirement | Priority |
|---|---|---|
| R-01 | Extract the v1 invoice schema (vendor, NPWP tax ID, buyer, numbers, dates, currency, line items, subtotal, discount, tax rate, tax base and amount, other charges, total, payment details). Unknown fields are `null` with a reason, never guessed. | Must |
| R-02 | Normalise Indonesian formats: `Rp 1.234.567,00`, `1,234,567.00`, `dd/mm/yyyy`, Indonesian month names. | Must |
| R-03 | Validate in code: line items sum to subtotal; subtotal − discount + tax + other charges = total; tax matches rate; dates parse and due ≥ invoice date; NPWP format; known currency. | Must |
| R-04 | Re-check failed fields with read-only tools, at most 2 revision rounds (ADR 0003). | Must |
| R-05 | Field confidence from evidence, calibrated so `high` meets the target accuracy (ADR 0002). | Must |
| R-06 | Auto-approve only if every required field is `high`, every check passes and no injection flag is raised; otherwise review (ADR 0004). | Must |
| R-07 | Treat documents as untrusted; the model cannot approve, write or export (ADR 0004). | Must |
| R-08 | Trace every step and show it in the UI (ADR 0007). | Must |
| R-09 | Upload is idempotent by file hash (ADR 0006). | Must |
| R-10 | Browser flow from upload to export without the command line: Upload, Documents, Document detail, Review queue, Dashboard, Exports, Settings pages. | Must |
| R-11 | Review screen: page image beside fields, confidence colours, click-to-highlight, keyboard shortcuts, masked account numbers, approve / correct and approve. | Must |
| R-12 | Corrections saved as labelled data and exportable as Mensura test cases. | Must |
| R-13 | Failed documents go to review, never to export. | Must |
| R-14 | ERP-ready CSV/JSON export by date range; optional signed webhook with delivery log and retries. | Must |
| R-15 | Demo mode caps uploads per day and model spend per day. | Must |
| R-16 | Single local user protected by a password from an environment variable. | Must |
| R-17 | Logs never contain document content or account numbers. | Must |
| R-18 | Evaluation compares three approaches; synthetic and real-receipt results reported separately. | Must |
| R-19 | Optional Catena Audit events that never block processing. | Should |
| R-20 | Flag byte-different duplicates (same vendor, invoice number and total) for review. | Should |

## Acceptance criteria

1. `make up && make demo` runs end to end on a clean machine.
2. `reports/evaluation.md` compares all three approaches with real numbers; synthetic and real-receipt results are separate.
3. Auto-approved fields meet the target accuracy on the test set, or the report says plainly that they don't and by how much.
4. All prompt-injection cases are handled safely.
5. A first-time user uploads an invoice in the browser and follows it to export without the command line; a reviewer clears a queued document and the correction becomes a test case.
6. All tests and linters pass in CI.

## Release plan

| Phase | Delivers | Gate |
|---|---|---|
| 0 | Repo skeleton, design docs | Owner approval |
| 1 | Schema, normalisers, synthetic generator, receipt dataset (licence checked), OCR baseline + first evaluation | Owner approves schema and data |
| 2 | Single-pass vision extraction, validation rules, evaluation vs baseline | Owner approval |
| 3 | Tools, bounded loop, tracing, confidence + calibration, routing, three-way evaluation | Owner approval |
| 4 | API, worker, web UI, demo mode, exports, webhook, Catena | — |
| 5 | Docker Compose, `make demo`, CI with evaluation gate, docs refresh, final report | Owner approval |

## Defaults decided at Phase 0 sign-off

The owner asked for sensible defaults; each can be changed later through config or a new ADR.

| Topic | Default | Why |
|---|---|---|
| Volume | Up to 1,000 documents a day, 1-2 workers | One operations team; model latency is the bottleneck, not the queue |
| Upload limits | 20 MB and 50 pages per file | Covers multi-page invoices; blocks abuse |
| ERP CSV | One row per line item, invoice fields repeated, `.` decimals, `YYYY-MM-DD` dates, ISO 4217 currency | Most ERP import templates take line-level rows |
| Required fields for auto-approval | vendor name, invoice number, invoice date, currency, subtotal, tax amount, total; account number when present | These are what payment depends on |
| Mensura | Provisional suite format written by Scriba until Mensura publishes one | `mensura` repo is still empty |
| Catena | Client sends JSON events with bearer key; contract to be confirmed | `catena` repo is still empty |

## Open questions

1. Mensura suite format and Catena event API (both repos empty).
2. Second-pass model and pinned OpenRouter providers (chosen with Phase 2 numbers).
