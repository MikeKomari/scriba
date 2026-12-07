# 0007. Trace every agent step and show it in the review UI

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
When a reviewer or auditor asks "why did Scriba say this total is 1.250.000?", the answer must be visible, not reconstructed from memory. Model behaviour also needs to be debugged and costed.

## Decision
We chose **to record every step (model inputs and outputs, tool calls with inputs and outputs, revisions, tokens, cost, latency) in PostgreSQL and show it in the document detail page** over **logging only final results** because decisions must be explainable after the fact.

## Alternatives considered
| Option | Why not |
|---|---|
| Final result only | Cannot explain or debug a decision. |
| External tracing service | Sends document content to another third party. |

## Consequences
- Good: every field value can be traced to the step that produced it.
- Bad: traces hold document content, so they are protected like documents.
- Accepted risk: accepting extra storage per document because auditability is a core requirement. Application logs stay free of document content and account numbers; only traces hold them.
