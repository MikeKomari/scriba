# 0001. Extract with a vision model and check with code, instead of training a layout model

- **Status:** Accepted (provider and model input amended by [0011](0011-deepseek-on-nous-portal-reading-ocr-text.md))
- **Date:** 2026-12-07

## Context
Scriba must read Indonesian invoices in many layouts, including scans. Training a layout model (one that learns where fields sit on a page) needs thousands of labelled invoices and a GPU. We have neither. A general vision model can read a page it has never seen, but it can make mistakes, so its output cannot be trusted as-is.

## Decision
We chose **a hosted vision model (Gemini first, behind a provider interface) whose output is checked by deterministic code** over **training or fine-tuning a layout model** because it ships without labelled data or GPUs, and the code checks catch the model's arithmetic and reading errors.

## Alternatives considered
| Option | Why not |
|---|---|
| Train a layout model (for example LayoutLM-style) | Needs labelled data and GPUs we don't have; out of scope for v1. |
| OCR + rules only | Kept as the evaluation baseline. Breaks on unseen layouts; each new layout needs new rules. |

## Consequences
- Good: works on new layouts from day one; the provider interface lets us swap models.
- Good: arithmetic and format errors are caught by code, not by trusting the model.
- Bad: every document costs a model API call; cost per document is measured in the evaluation.
- Accepted risk: accepting per-document API cost and processing of page images by an external provider because it ships without training. The README states this plainly.
