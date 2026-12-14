# NepForm AI synthetic evaluation data

## OCR image set

- ID: `synthetic_citizenship_image_quality_v1`
- Sources: two generated synthetic citizenship-style specimens, including Nepali digits; no real identity data.
- Ground truth: separate UTF-8 transcriptions for each source image.
- Variants: each source has 2.5-degree global rotation, perspective skew, low illumination, Gaussian blur, low contrast, and deterministic Gaussian noise. `generate_ocr_variants.py` regenerates the 12 variants and manifest.
- Split: evaluation-only; no training split because the set is far too small for model training.
- Historical metrics: CER and whitespace-token WER from actual PaddleOCR predictions before the project's switch to Tesseract. These values are not results for the current OCR engine.
- Known limitation: fourteen images are derived from two source specimens. They are not fourteen independent documents and cannot support population-level accuracy claims.

## Extraction set

- ID: `synthetic_citizenship_extraction_v1`
- Three bilingual/mixed synthetic OCR-line cases, with 27 expected field values.
- Used to measure exact normalized field-value match for citizenship number, names, BS birth/issue dates, gender, parent names, address, and issuing authority.
- It evaluates the parser after OCR; it does not measure OCR recognition or arbitrary layouts.

## Form-label set

- ID: `synthetic_bilingual_form_labels_v1`
- 26 hand-written synthetic webpage labels with canonical target fields, script group, semantic paraphrases, an ambiguous label, and an unrelated label.
- Used to compare deterministic aliases with dictionary plus local semantic similarity.
- Profile values in the evaluator are synthetic placeholders. Evaluation output stores only aggregate metrics, not labels or values.
- Known limitation: the examples are authored from the same small field taxonomy used in the matcher, so results are optimistic and not independent.

No private, consented, or official identity document is included in this evaluation set. It is unsuitable for claims about real-document performance or official document authenticity.
