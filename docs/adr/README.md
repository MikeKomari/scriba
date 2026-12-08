# Architecture Decision Records

Accepted ADRs are binding. To change one, propose a new ADR that supersedes it.

| # | Title | Status | Date |
|---|---|---|---|
| [0001](0001-vision-model-with-code-validation.md) | Extract with a vision model and check with code, instead of training a layout model | Accepted (amended by 0011) | 2026-12-07 |
| [0002](0002-evidence-based-confidence.md) | Build field confidence from evidence, not from the model's own opinion | Accepted | 2026-12-07 |
| [0003](0003-bounded-agent-loop.md) | Bound the agent to at most 2 revision rounds | Accepted | 2026-12-07 |
| [0004](0004-routing-by-code-untrusted-documents.md) | Routing is decided by code; documents are untrusted input | Accepted | 2026-12-07 |
| [0005](0005-postgres-job-queue.md) | Use PostgreSQL as the job queue (SKIP LOCKED), not Redis or Kafka | Accepted | 2026-12-07 |
| [0006](0006-idempotent-ingestion-by-hash.md) | Ingestion is idempotent by file hash | Accepted | 2026-12-07 |
| [0007](0007-trace-every-agent-step.md) | Trace every agent step and show it in the review UI | Accepted | 2026-12-07 |
| [0008](0008-modular-monolith-api-and-worker.md) | One Python codebase, run as two processes: API and worker | Accepted | 2026-12-07 |
| [0009](0009-outbox-for-webhook-and-audit.md) | Deliver webhooks and Catena audit events through an outbox table | Accepted | 2026-12-07 |
| [0010](0010-deepseek-via-openrouter.md) | Use DeepSeek V4.1 Flash through OpenRouter as the first model provider | Superseded by 0011 | 2026-12-07 |
| [0011](0011-deepseek-on-nous-portal-reading-ocr-text.md) | Use DeepSeek V4.1 Flash on Nous Portal, reading the document's text instead of page images | Accepted | 2026-12-07 |
| [0012](0012-baseline-fallback-without-model-access.md) | Without model access, extract with the OCR + rules baseline and send everything to review | Accepted | 2026-12-08 |
