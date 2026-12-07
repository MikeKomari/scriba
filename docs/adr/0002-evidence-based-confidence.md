# 0002. Build field confidence from evidence, not from the model's own opinion

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
Routing decides whether a document skips human review. If confidence is wrong, a wrong number is auto-approved, which is the one outcome Scriba must never allow. Models' self-reported confidence is poorly calibrated: a model can be "95% sure" of a misread digit.

## Decision
We chose **evidence-based confidence** over **model self-reported confidence** because evidence can be checked and calibrated.

Each field is scored from four signals:
1. The validation rules that involve the field pass.
2. Two independent extraction passes agree (different prompt or model, configurable).
3. The value appears in the page's OCR text.
4. A QR code or the vendor master list confirms it, where available.

The signals combine into `high`, `medium` or `low` with documented rules. The rules are tuned on the validation set so that fields marked `high` reach the target accuracy (default 99%, configurable), then reported on the held-out test set.

## Alternatives considered
| Option | Why not |
|---|---|
| Model self-reported confidence | Not calibrated; cannot be audited. |
| Token log-probabilities | Not available from every provider; still measures the model's belief, not evidence. |

## Consequences
- Good: every `high` can be explained ("totals add up, both passes agree, found in OCR").
- Good: calibration produces a number we can show: accuracy of `high` fields.
- Bad: the second extraction pass roughly doubles model cost per document.
- Accepted risk: accepting that some correct fields are marked `medium` or `low` (more human review) because a lower straight-through rate is cheaper than an auto-approved wrong total.
