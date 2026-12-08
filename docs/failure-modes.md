# Failure modes

What can break in Scriba, how we notice, and what happens next. The guiding rule: when in doubt, a document goes to a person; it is never auto-approved or exported by mistake.

Status: built and covered by integration tests (`tests/test_api.py`) except where marked *(planned)*.

| Component | Failure | How we detect it | What users see | What happens automatically | What a human does |
|---|---|---|---|---|---|
| PostgreSQL | Down or unreachable | `/readyz` returns 503 with `database` not ok | Uploads and pages fail with an error | Worker logs "database unavailable", waits and reconnects; no job is lost (jobs live in the database) | [Database down](runbook.md#database-down) |
| PostgreSQL | Disk full | Error type in API and worker logs | Uploads fail | None | [Disk full](runbook.md#disk-full) |
| File store | Volume full or not writable | `/readyz` returns 503 with `storage` not writable | Uploads fail | None | [Disk full](runbook.md#disk-full) |
| Model API (Nous Portal) | Down, rate-limited or slow | `scriba_model_calls{result="error"}`; trace errors; `scriba_queue_oldest_seconds` grows | Documents stay in "processing" longer | Retry with exponential back-off up to `WORKER_MAX_ATTEMPTS`; then `failed` → review queue | [Model API failing](runbook.md#model-api-failing) |
| Model | Returns invalid JSON or wrong schema | Schema check fails; trace step | Nothing unless repeated | Treated as a failed attempt; retried; then `failed` → review | [Model API failing](runbook.md#model-api-failing) |
| Model | Returns wrong values | Validation rules, pass disagreement, OCR mismatch | Document in review with reasons | Fields scored `low`/`medium`; routed to review | Reviewer corrects; correction becomes a test case |
| Model | Manipulated by text in the document | Injection scanner flag; evidence checks | Document in review, reason "suspicious text" | Routed to review; model has no write tools and no say in routing | Reviewer checks; report the sample as a test case |
| Model API key | Expired or revoked | 401/403 from provider in trace; `scriba_model_calls{result="error"}` | All documents fail after retries | Retries, then `failed` → review | [Secrets missing or expired](runbook.md#secrets-missing-or-expired) |
| Model API key | Not set | `/v1/system` says `model_available: false` | Banner "model off"; every document in review with reason `model_unavailable` | OCR + rules baseline extracts; nothing is auto-approved ([ADR 0012](adr/0012-baseline-fallback-without-model-access.md)) | Set `MODEL_API_KEY`, restart, reprocess waiting documents if wanted |
| Model spend | Demo daily cost cap reached | `usage_daily` check | Documents arrive in review with reason `model_unavailable` | Baseline extracts instead of the model until the next day (UTC) | None, or raise the cap deliberately |
| Uploads | Demo daily upload cap reached | `usage_daily` check | Upload refused with 429 "daily upload limit" | Refused until the next day (UTC); repeats of a known file still return it | None |
| Worker | Crashes mid-job | `scriba_queue_oldest_seconds` grows; worker process gone | Document stays "processing" | The attempt was counted before work began; the row lock is released with the connection; the job is claimable again after its back-off | [Worker stuck or crashed](runbook.md#worker-stuck-or-crashed) |
| Worker | Poison document (crashes every time) | Attempt count reaches max | Document shows `failed` with reason | Marked `failed` → review queue | Reviewer types values or rejects |
| Tesseract / QR decoder | Error on a page | Tool error or evidence error in trace | Lower confidence, more reviews | Tool error returned to the model as a result; loop continues. A QR failure only means less evidence | None unless persistent |
| Model (pass B) | Unreachable or invalid output | Trace step with error | Document in review | Processing continues without pass B; no field can be `high`, so it goes to review | [Model API failing](runbook.md#model-api-failing) if persistent |
| Model (re-check) | Loops on tool calls, edits fields it should not, or makes things worse | Trace: revision steps with status `rejected` or `no_answer` | Document in review with the failing checks | Tool calls capped per round; at most 2 rounds; edits outside failing fields ignored; a revision with more failing checks rejected | None |
| Vendor master | Bank account on the invoice differs from the list | Vendor-master contradiction on `payment.account_number` | In review, reason "QR code or vendor list states a different value" | Any contradicted field, required or not, routes to review | Confirm the change with the vendor out of band before approving |
| ERP webhook | Receiver down or returns errors | Delivery log (`GET /v1/webhook-deliveries`); `scriba_outbox_events{target="webhook",state="dead"}` | Exports page shows failures | Retries with back-off; then `dead`; approval itself is unaffected | [Webhook failing](runbook.md#webhook-failing) |
| Catena Audit | Down or slow | `scriba_outbox_events{target="catena"}` pending or dead | Nothing | Best effort retries; never blocks processing | None required; check later |
| API / UI deploy | Bad release | Errors after deploy; CI failure | Errors or wrong behaviour | None | [Roll back](runbook.md#roll-back) |
| Duplicate upload | Same file uploaded again | Hash match | Linked to existing document | No new job (ADR 0006) | None |
| Duplicate invoice | Same invoice, different file bytes | Business duplicate check (PRD R-20): same vendor, invoice number and total | In review, reason "possible duplicate" | Routed to review | Reviewer rejects or approves |
| Review | Two edits to the same document | `expected_version` mismatch | 409 "document changed, reload" | Second write rejected | Reload and review again |

## Gaps (no detection yet)

- No alerting in v1: failures are visible on the dashboard, in `/metrics` and in logs only.
- No latency histogram for model calls; latency per step is in the trace.
