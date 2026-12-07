# 0009. Deliver webhooks and Catena audit events through an outbox table

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
On approval Scriba may call an ERP webhook and log events to Catena Audit. Either can be down. Approval must not fail because they are down, and an event must not be lost or sent twice without the receiver being able to tell.

## Decision
We chose **a transactional outbox: the event is written in the same transaction as the approval, then the worker delivers it with retries and back-off, logging every attempt** over **calling the webhook inline** because approval stays fast and reliable, and nothing is lost.

Each event has a stable ID sent with every attempt, so receivers can drop duplicates. Webhook bodies are signed with HMAC-SHA256 using `WEBHOOK_SECRET`. Catena events are best effort: failures are logged and never block processing.

## Alternatives considered
| Option | Why not |
|---|---|
| Inline HTTP call on approval | Approval fails or hangs when the receiver is down. |
| Fire-and-forget background task | Lost on crash; no delivery log. |

## Consequences
- Good: delivery log for the Exports page comes for free.
- Bad: delivery is at-least-once; receivers must de-duplicate by event ID.
