# Runbook

What to do when Scriba breaks. Scriba runs as Docker Compose services `db`, `api`, `worker` and `ui` (`make up`). In the commands below, `$API` is the API address (default `http://localhost:8000`) and `$TOKEN` is `API_TOKEN`.

## Deploy

On the host:

```bash
git pull
```

```bash
make up
```

`make up` waits until every service is healthy. Confirm: `curl -fsS $API/readyz` returns 200, and the Dashboard loads at http://localhost:3000. Logs: `docker compose logs --tail=100 api worker ui`.

## Roll back

1. Check out the previous release tag: `git checkout <previous-tag>`.
2. Run `make up`.
3. Confirm `/readyz` returns 200 and a test upload reaches a final status.
4. If a bad release wrote wrong extractions, re-queue each affected document that is still `in_review` or `failed`:

   ```bash
   curl -fsS -X POST -H "Authorization: Bearer $TOKEN" $API/v1/documents/<id>/reprocess
   ```

   Approved, rejected and exported documents cannot be reprocessed: human decisions are never overwritten.

Migrations are additive in v1, so the previous version runs against the newer schema.

## Database down

- **Symptom:** API returns 500/503; `/readyz` returns 503 with `"database"` not `ok`; worker logs "database unavailable; retrying".
- **Check:** `docker compose ps db` and `docker compose logs --tail=100 db`.
- **Fix:** `make db-up`. If it does not start, read the log for disk or permission errors.
- **Roll back if the fix fails:** restore the latest database backup (backup procedure: OPEN QUESTION, not defined for v1).
- **Escalate to:** the project owner.

## Disk full

- **Symptom:** uploads fail; `/readyz` shows `"storage": "not writable"`; database write errors in logs.
- **Check:** `df -h` on the host; `docker system df`.
- **Fix:** remove cached page images (`find $STORAGE_DIR -name '*.p*.png' -delete`; they are re-rendered on demand) and unused Docker images (`docker image prune`). Never delete the uploaded files themselves: they are referenced by hash from the database.
- **Roll back if the fix fails:** move the storage volume to a larger disk and restart.
- **Escalate to:** the project owner.

## Model API failing

- **Symptom:** documents stay "processing" for long, then become `failed`; traces show model errors.
- **Check:** `curl -s $API/metrics | grep scriba_model_calls` (errors rising); trace errors on a failed document's detail page; provider status page.
- **Fix:** if rate-limited, lower worker count; if the provider is down, wait. Jobs retry automatically. Once the provider recovers, re-queue `failed` documents with `POST /v1/documents/<id>/reprocess` (see [Roll back](#roll-back)).
- **Roll back if the fix fails:** switch `MODEL_NAME` to a known-good model and restart the worker.
- **Escalate to:** the project owner.

## Secrets missing or expired

- **Symptom:** every model call fails with 401/403; webhook receiver rejects signatures; UI login fails; API answers 401 to everything (`API_TOKEN` empty or different from the UI's).
- **No model key at all** is not an outage: documents go to review with reason `model_unavailable` ([ADR 0012](adr/0012-baseline-fallback-without-model-access.md)).
- **Check:** confirm the variables are set (not their values): `docker compose exec worker env | cut -d= -f1 | grep -E 'MODEL_API_KEY|WEBHOOK_SECRET|API_TOKEN'`.
- **Fix:** put the new value in `.env` (never commit it) and run `make up` (Compose recreates the services whose settings changed). `API_TOKEN` and `ADMIN_PASSWORD` changes sign the web user out.
- **Roll back if the fix fails:** restore the previous key if it is still valid.
- **Escalate to:** whoever owns the provider account.

## Worker stuck or crashed

- **Symptom:** documents stay "processing"; queue size grows on the dashboard.
- **Check:** `curl -s $API/metrics | grep -E 'scriba_jobs|scriba_queue_oldest'`; `docker compose ps worker`; `docker compose logs --tail=200 worker`.
- **Fix:** `docker compose restart worker`. A claimed job is released when the dead worker's connection closes and is retried after its back-off; the attempt is already counted, so a document that crashes the worker every time ends `failed` after `WORKER_MAX_ATTEMPTS`.
- **Roll back if the fix fails:** roll back to the previous release.
- **Escalate to:** the project owner.

## Webhook failing

- **Symptom:** Exports page shows failed deliveries.
- **Check:** delivery log on the Exports page or `GET /v1/webhook-deliveries` (status code and error per attempt); `curl -s $API/metrics | grep scriba_outbox_events`.
- **Fix:** fix the receiver or the `WEBHOOK_URL`; events retry automatically. Receivers must de-duplicate by event ID. Events marked `dead` (8 failed attempts) are re-sent by putting them back in the queue:

  ```bash
  docker compose exec db psql -U scriba -c "UPDATE outbox_events SET state='pending', attempts=0, run_after=now() WHERE state='dead' AND target='webhook'"
  ```

  Accepting a database command instead of a button because dead webhooks are rare in a single-user v1 and the command is safe to repeat (same event IDs).
- **Roll back if the fix fails:** the ERP pulls `GET /v1/exports?since=…` instead.
- **Escalate to:** the ERP owner.
