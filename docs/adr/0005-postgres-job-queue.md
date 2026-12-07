# 0005. Use PostgreSQL as the job queue (SKIP LOCKED), not Redis or Kafka

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
Uploads are processed by a background worker. Expected volume is that of one operations team (hundreds to low thousands of documents a day; to be confirmed), and each job is dominated by model calls of several seconds. PostgreSQL is already needed for documents, reviews and traces.

## Decision
We chose **a `jobs` table in PostgreSQL, claimed with `SELECT … FOR UPDATE SKIP LOCKED`** over **Redis or Kafka** because it needs no extra service and the job, the document status and the result change in the same transaction.

## Alternatives considered
| Option | Why not |
|---|---|
| Redis queue | Extra service to run and back up; job and data updates cannot share a transaction. |
| Kafka | Built for far higher volume; heavy to operate for one team's documents. |

## Consequences
- Good: one data store; job state is visible with plain SQL.
- Good: a crashed worker's lock is released when its transaction ends; jobs carry an attempt count and back-off time.
- Bad: polling adds up to `WORKER_POLL_SECONDS` of delay (default 1 s).
- Accepted risk: accepting a ceiling on throughput because model latency, not the queue, is the bottleneck. Revisit if queue wait time exceeds model time.
