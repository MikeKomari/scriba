# Runbook

What to do when Scriba breaks. Status: Phase 0. Only `make db-up`, `make db-down`, `make install` and `make check` exist today; steps that depend on later phases are marked *(from Phase N)*.

## Deploy

*(from Phase 5)* On the host:

```bash
git pull
```

```bash
make up
```

Confirm: `curl -fsS http://localhost:<api-port>/readyz` returns 200, and the Dashboard loads.

## Roll back

1. Check out the previous release tag: `git checkout <previous-tag>`.
2. Run `make up` *(from Phase 5)*.
3. Confirm `/readyz` returns 200 and a test upload reaches a final status.
4. If a bad release wrote wrong extractions, re-queue the affected documents (command added in Phase 4). Human approvals are never overwritten.

Migrations are additive in v1, so the previous version runs against the newer schema.

## Database down

- **Symptom:** API returns 503; `/readyz` fails; worker logs connection errors.
- **Check:** `docker compose ps db` and `docker compose logs --tail=100 db`.
- **Fix:** `make db-up`. If it does not start, read the log for disk or permission errors.
- **Roll back if the fix fails:** restore the latest database backup (backup procedure: OPEN QUESTION, not defined for v1).
- **Escalate to:** the project owner.

## Disk full

- **Symptom:** uploads fail; database write errors.
- **Check:** `df -h` on the host; `docker system df`.
- **Fix:** remove old rendered page caches and unused Docker images (`docker image prune`). Never delete files under the storage directory by hand: they are referenced by hash from the database.
- **Roll back if the fix fails:** move the storage volume to a larger disk and restart.
- **Escalate to:** the project owner.

## Model API failing

- **Symptom:** documents stay "processing" for long, then become `failed`; traces show model errors.
- **Check:** recent trace errors on a failed document's detail page; provider status page; worker logs for HTTP status codes.
- **Fix:** if rate-limited, lower worker count; if the provider is down, wait. Jobs retry automatically. Once the provider recovers, re-queue `failed` documents *(command from Phase 4)*.
- **Roll back if the fix fails:** switch `MODEL_PROVIDER`/`GEMINI_MODEL` to a known-good model and restart the worker.
- **Escalate to:** the project owner.

## Secrets missing or expired

- **Symptom:** every model call fails with 401/403; webhook receiver rejects signatures; UI login fails.
- **Check:** confirm the variables are set (not their values): `docker compose exec worker env | cut -d= -f1 | grep -E 'GEMINI_API_KEY|WEBHOOK_SECRET|API_TOKEN'` *(from Phase 5)*.
- **Fix:** put the new value in `.env` (never commit it) and restart the affected service.
- **Roll back if the fix fails:** restore the previous key if it is still valid.
- **Escalate to:** whoever owns the provider account.

## Worker stuck or crashed

- **Symptom:** documents stay "processing"; queue size grows on the dashboard.
- **Check:** `docker compose ps worker`; `docker compose logs --tail=200 worker` *(from Phase 5)*.
- **Fix:** `docker compose restart worker`. Claimed jobs are released when the crashed transaction ends and are retried.
- **Roll back if the fix fails:** roll back to the previous release.
- **Escalate to:** the project owner.

## Webhook failing

- **Symptom:** Exports page shows failed deliveries.
- **Check:** delivery log on the Exports page (status code and error per attempt).
- **Fix:** fix the receiver or the `WEBHOOK_URL`; events retry automatically. Events marked `dead` are re-sent from the Exports page *(from Phase 4)*. Receivers must de-duplicate by event ID.
- **Roll back if the fix fails:** the ERP pulls `GET /v1/exports?since=…` instead.
- **Escalate to:** the ERP owner.
