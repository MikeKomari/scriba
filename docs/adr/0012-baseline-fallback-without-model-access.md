# 0012. Without model access, extract with the OCR + rules baseline and send everything to review

- **Status:** Accepted
- **Date:** 2026-12-08

## Context
The model API key may be missing (a fresh install, the demo, an expired key) or the provider may be unreachable for a long time. The product still has to accept uploads and let a person get invoices to export. The owner chose this behaviour on 2026-12-08.

## Decision
We chose **to extract with the OCR + rules baseline when no model key is configured, and to route every such document to review** over **holding jobs until a key is set** because the whole browser flow (upload, review, export) stays usable and the safety rule is unchanged: nothing is auto-approved without the evidence the agent produces.

Concretely:
- "No key" means `MODEL_API_KEY` is empty. The worker records `extractor: baseline` on the extraction and adds the review reason `model_unavailable`.
- The baseline has no second pass and no confidence, so routing can never auto-approve; the code also forces review whatever the fields say.
- With a key, a model error is still retried and then `failed` (TSD failure handling); the worker does not silently switch to the baseline mid-outage.
- The UI shows a banner while the model is off.

## Alternatives considered
| Option | Why not |
|---|---|
| Jobs wait until a key is set | The app looks broken; nothing can be reviewed or exported. |
| Scripted fake model for the demo | Shows auto-approvals that no real model produced; misleading. |

## Consequences
- Good: `make up && make demo` works on a clean machine with no secrets.
- Good: reviewers start from baseline values instead of an empty form.
- Bad: baseline values are weaker (84.2% field accuracy on synthetic invoices, 20.1% on real receipts, `reports/evaluation.md`), so review takes longer.
- Accepted risk: accepting 0% straight-through without a key because auto-approval without evidence would break the core promise.
