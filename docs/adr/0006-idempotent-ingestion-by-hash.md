# 0006. Ingestion is idempotent by file hash

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
The same invoice is often uploaded twice: a retried upload, a forwarded copy, a double click. Processing it twice wastes model spend and can export the same invoice twice into the ERP, which risks double payment.

## Decision
We chose **to identify each upload by the SHA-256 hash of its bytes and store files content-addressed by that hash** over **creating a new document per upload** because the same file then always maps to the same document. `POST /v1/documents` with a file already seen returns the existing document (HTTP 200, not 201) and starts no new job.

## Alternatives considered
| Option | Why not |
|---|---|
| New document per upload | Duplicate spend and risk of duplicate export. |
| Client-supplied idempotency key | Clients (and the browser) don't have a natural key; the hash is one. |

## Consequences
- Good: retries are safe; storage holds each file once.
- Bad: the same invoice rescanned (different bytes) is not caught by the hash.
- Accepted risk: accepting that byte-different duplicates pass ingestion because a separate business-level check (same vendor, invoice number and total) flags them for review. That check is planned, not built.
