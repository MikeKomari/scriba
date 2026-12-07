# 0003. Bound the agent to at most 2 revision rounds

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
When validation fails, the model can fix specific fields by re-reading them with tools. An open-ended agent can loop, run up cost and latency, and drift. Most fixes are expected in the first round; this is to be confirmed by the evaluation.

## Decision
We chose **a bounded loop: at most 2 revision rounds after the first extraction, each with a capped number of tool calls** over **an open-ended agent** because cost, latency and behaviour stay predictable.

In each round the model receives only the specific validation failures, may call read-only tools (`validate`, `ocr_region`, `decode_qr`, `lookup_vendor`, `calc`) and returns a full revised JSON, which is schema-checked and re-validated. After round 2 the loop stops whatever the result; routing then decides.

## Alternatives considered
| Option | Why not |
|---|---|
| Open-ended agent until "done" | Unbounded cost and latency; the model decides when to stop. |
| No revision (single pass) | Kept as evaluation approach 2 so the loop has to prove its value. |

## Consequences
- Good: worst-case cost and latency per document are known in advance.
- Good: tool errors are returned to the model as results, never crash the loop.
- Bad: some fixable documents go to review after round 2.
- Accepted risk: accepting a few extra reviews because predictable cost matters more.
