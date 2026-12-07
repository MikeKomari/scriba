# 0011. Use DeepSeek V4.1 Flash on Nous Portal, reading the document's text instead of page images

- **Status:** Accepted
- **Date:** 2026-12-07
- **Supersedes:** [0010](0010-deepseek-via-openrouter.md)
- **Amends:** [0001](0001-vision-model-with-code-validation.md): the model reads document text, not page images. The rest of 0001 (a hosted model checked by deterministic code, no training) stands.

## Context
The owner chose Nous Portal (an OpenAI-compatible inference API at `inference-api.nousresearch.com`) instead of OpenRouter, and DeepSeek V4.1 Flash for cost. Nous Portal's model page lists DeepSeek V4.1 Flash as a text model; image input is not listed (to be confirmed against the live model list). The owner decided: if it cannot take images, DeepSeek reads text.

## Decision
We chose **DeepSeek V4.1 Flash on Nous Portal, given the PDF text layer when present and Tesseract OCR text otherwise** over **a vision model that reads page images** because the owner prefers the lower cost and this provider.

The document text is sent inside a clearly delimited data block, with page markers. OCR word boxes stay in Scriba: they are used for evidence (ADR 0002), for highlighting in the review UI, and by the `ocr_region` tool, which lets the agent re-read a region at higher resolution (ADR 0003).

## Alternatives considered
| Option | Why not |
|---|---|
| A vision model on Nous Portal (image input) | Owner chose DeepSeek on text for cost. Can be revisited per ADR if scans prove too weak. |
| DeepSeek on OpenRouter with images (ADR 0010) | Owner moved to Nous Portal. |

## Consequences
- Good: cheaper; only text leaves Scriba, not page images.
- Good: the same OCR text feeds the baseline, the model and the evidence checks, so comparisons are fair.
- Bad: on scans, accuracy is capped by OCR quality. A misread digit the model cannot see is only caught by validation, pass disagreement or a re-OCR in the agent loop.
- Bad: layout cues (which number sits in which column) are partly lost in plain text.
- Accepted risk: accepting lower accuracy on poor scans because the cost saving matters more to the owner, and the routing rules (ADR 0004) send doubtful documents to review instead of approving them.
- Privacy: document text (including account numbers) is sent to Nous Portal and its model host. The README says so.
