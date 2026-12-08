# Failure modes

What can break in Scriba, how we notice, and what happens next. The guiding rule: when in doubt, a document goes to a person; it is never auto-approved or exported by mistake.

Status: designed, not built. Detection signals marked *(planned)* do not exist yet.

| Component | Failure | How we detect it | What users see | What happens automatically | What a human does |
|---|---|---|---|---|---|
| PostgreSQL | Down or unreachable | `/readyz` fails *(planned)*; API returns 503 | Uploads and pages fail with an error | Worker stops claiming jobs and retries the connection; no job is lost (jobs live in the database) | [Database down](runbook.md#database-down) |
| PostgreSQL | Disk full | Write errors in logs *(planned)* | Uploads fail | None | [Disk full](runbook.md#disk-full) |
| File store | Volume full or not writable | `/readyz` storage check *(planned)* | Uploads fail with 503 | None | [Disk full](runbook.md#disk-full) |
| Model API (Nous Portal) | Down, rate-limited or slow | Model error and latency metrics *(planned)*; trace errors | Documents stay in "processing" longer | Retry with exponential back-off up to `WORKER_MAX_ATTEMPTS`; then `failed` → review queue | [Model API failing](runbook.md#model-api-failing) |
| Model | Returns invalid JSON or wrong schema | Schema check fails; trace step | Nothing unless repeated | Treated as a failed attempt; retried; then `failed` → review | [Model API failing](runbook.md#model-api-failing) |
| Model | Returns wrong values | Validation rules, pass disagreement, OCR mismatch | Document in review with reasons | Fields scored `low`/`medium`; routed to review | Reviewer corrects; correction becomes a test case |
| Model | Manipulated by text in the document | Injection scanner flag; evidence checks | Document in review, reason "suspicious text" | Routed to review; model has no write tools and no say in routing | Reviewer checks; report the sample as a test case |
| Model API key | Missing, expired or revoked | 401/403 from provider in trace *(planned metric)* | All documents fail after retries | Retries, then `failed` → review | [Secrets missing or expired](runbook.md#secrets-missing-or-expired) |
| Model spend | Demo daily cost cap reached | `usage_daily` check | Upload page says the daily limit is reached | Uploads refused (429) until next day; queued jobs wait | None, or raise the cap deliberately |
| Worker | Crashes mid-job | Job stays `running` past its lease *(planned)*; queue age metric *(planned)* | Document stays "processing" | Transaction rolls back, lock released, job claimable again; attempt counted | [Worker stuck or crashed](runbook.md#worker-stuck-or-crashed) |
| Worker | Poison document (crashes every time) | Attempt count reaches max | Document shows `failed` with reason | Marked `failed` → review queue | Reviewer types values or rejects |
| Tesseract / QR decoder | Error on a page | Tool error or evidence error in trace | Lower confidence, more reviews | Tool error returned to the model as a result; loop continues. A QR failure only means less evidence | None unless persistent |
| Model (pass B) | Unreachable or invalid output | Trace step with error | Document in review | Processing continues without pass B; no field can be `high`, so it goes to review | [Model API failing](runbook.md#model-api-failing) if persistent |
| Model (re-check) | Loops on tool calls, edits fields it should not, or makes things worse | Trace: revision steps with status `rejected` or `no_answer` | Document in review with the failing checks | Tool calls capped per round; at most 2 rounds; edits outside failing fields ignored; a revision with more failing checks rejected | None |
| Vendor master | Bank account on the invoice differs from the list | Vendor-master contradiction on `payment.account_number` | In review, reason "QR code or vendor list states a different value" | Any contradicted field, required or not, routes to review | Confirm the change with the vendor out of band before approving |
| ERP webhook | Receiver down or returns errors | Delivery log on Exports page; outbox `dead` count *(planned metric)* | Exports page shows failures | Retries with back-off; then `dead`; approval itself is unaffected | [Webhook failing](runbook.md#webhook-failing) |
| Catena Audit | Down or slow | Outbox delivery errors in logs | Nothing | Best effort retries; never blocks processing | None required; check later |
| API / UI deploy | Bad release | Errors after deploy; CI failure | Errors or wrong behaviour | None | [Roll back](runbook.md#roll-back) |
| Duplicate upload | Same file uploaded again | Hash match | Linked to existing document | No new job (ADR 0006) | None |
| Duplicate invoice | Same invoice, different file bytes | Business duplicate check *(planned, PRD R-20)* | In review, reason "possible duplicate" | Routed to review | Reviewer rejects or approves |
| Review | Two edits to the same document | `expected_version` mismatch | 409 "document changed, reload" | Second write rejected | Reload and review again |

## Gaps (no detection yet)

- No alerting in v1: failures are visible on the dashboard and in logs only.
- All metrics and `/readyz` checks above are planned for Phase 4.
