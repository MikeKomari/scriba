# 0008. One Python codebase, run as two processes: API and worker

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
Scriba has an HTTP API, background processing and a web UI. One team builds and runs it.

## Decision
We chose **a modular monolith: one Python package (`scriba`) with clear internal boundaries, started either as the API or as the worker, plus a separate Next.js UI** over **separate microservices** because there is one team and one database, and the API and worker share the domain code (schema, validation, confidence, routing).

Boundaries (Clean Architecture): `domain` (pure rules, no I/O) ← `application` (pipeline, agent loop) ← `adapters` (model provider, OCR, QR, PostgreSQL, file store, webhook, Catena) and `entrypoints` (API, worker, CLI).

## Alternatives considered
| Option | Why not |
|---|---|
| Microservices (extract, validate, review …) | Network calls and deployments without a team or scale reason. |
| Single process doing API and work | A slow model call would block uploads; can't scale workers separately. |

## Consequences
- Good: one image, two commands; domain rules tested without I/O.
- Bad: boundaries are enforced by review and import rules, not by the network.
