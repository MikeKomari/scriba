# 0010. Use DeepSeek V4.1 Flash through OpenRouter as the first model provider

- **Status:** Superseded by [0011](0011-deepseek-on-nous-portal-reading-ocr-text.md)
- **Date:** 2026-12-07
- **Amends:** [0001](0001-vision-model-with-code-validation.md) (only its provider choice; the decision to use a hosted vision model checked by code stands)

## Context
ADR 0001 named Gemini as the first provider. The owner finds Gemini too expensive for this project. DeepSeek V4.1 Flash accepts page images as input on OpenRouter (OpenRouter, "Does DeepSeek V4 Have Vision?", 2026). Published prices differ between sources and change often, from about $0.17 to $0.30 per million input tokens, so cost is measured from real runs, not taken from price lists.

## Decision
We chose **DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash`) called through OpenRouter's OpenAI-compatible API** over **Gemini** because the owner asked for the cheaper model, and the provider interface from ADR 0001 makes the swap a configuration change.

## Alternatives considered
| Option | Why not |
|---|---|
| Gemini | Owner's cost constraint. |
| DeepSeek's own API directly | OpenRouter lets us switch models or pin providers without new code; to be reconsidered if OpenRouter adds cost or latency. |

## Consequences
- Good: lower cost per document (measured in Phase 2).
- Good: one API shape (OpenAI-compatible) for the first and second extraction passes, so the second pass can use another model on OpenRouter.
- Bad: OpenRouter routes each request to one of several hosting providers. Accuracy, latency and data handling can differ between them. We pin providers in config once Phase 2 shows which are reliable.
- Accepted risk: accepting that page images pass through OpenRouter and a third-party model host, possibly outside Indonesia, because the owner chose cost over hosting location for v1. The README says so.
