# AGENTS.md — NepForm AI

This file provides project context and working instructions for AI coding agents (including OpenAI Codex) and human contributors. Read it before making changes.

## 1. Project overview

**Project name:** NepForm AI  
**Project type:** Research-oriented AI application + browser extension  
**Primary goal:** Help users in Nepal reduce repetitive form-filling by extracting information from documents they provide, organizing it into a user-reviewed profile, understanding online form fields in Nepali and English, and filling matching fields only after user approval.

NepForm AI is not simply an OCR demo. It combines:

1. Document image preprocessing and OCR.
2. Document-type classification.
3. Structured information extraction.
4. Nepali/English text and value normalization.
5. Webpage form-field detection.
6. Semantic and rule-based field matching.
7. Human-reviewed browser autofill.
8. Evaluation of accuracy, errors, and usability.

The project is also intended as a research prototype relevant to Nepali OCR, information extraction, multilingual NLP, information retrieval, and digital accessibility.

## 2. Product vision and user workflow

The intended user workflow is:

1. The user installs the browser extension.
2. The user uploads a document they are authorized to use.
3. The backend classifies the document and extracts candidate fields.
4. The system displays the original values, normalized values, source document, and confidence information.
5. The user corrects and confirms the extracted information.
6. Confirmed values are stored in a structured personal profile, subject to the user's retention choice.
7. On a supported webpage, the extension detects visible form fields.
8. The system suggests mappings between webpage fields and profile fields.
9. The user reviews the proposed mappings and values.
10. The extension fills only the fields explicitly approved by the user.
11. The user independently reviews and submits the website form.

**The extension must never submit a form automatically.**

## 3. Initial supported documents and scope

The intended document categories are:

- Nepali citizenship certificate.
- National Identity Card.
- Passport.
- Academic certificates.

These categories are the long-term target, not a promise that every layout is supported in the first release.

### MVP priority

Build a complete, demonstrable vertical slice first:

- One citizenship document format using synthetic, specimen, redacted, or explicitly consented samples.
- One additional document category if time permits (preferably passport or academic certificate).
- Nepali and English field labels.
- A small, controlled set of local demo webpages.
- Review-before-fill workflow.
- No official document authenticity claims.

Do not attempt to support every government website or every document layout in the MVP.

## 4. Core design principles

- **Human in the loop:** OCR and AI outputs are suggestions until the user confirms them.
- **Preserve source values:** Never overwrite original extracted text with normalized or generated text.
- **Traceability:** Every profile value should retain its source document and extraction provenance.
- **Conservative matching:** An uncertain field match must be left unfilled or sent for user review.
- **Privacy by design:** Minimize collection, transmission, retention, and logging of identity information.
- **Modular architecture:** OCR, extraction, normalization, form detection, and matching must be separable and testable.
- **Evidence-based claims:** Do not claim support, accuracy, or authenticity verification without tests and evidence.
- **Accessible UX:** Use clear language, visible error states, keyboard-friendly controls, and Nepali/English labels where practical.

## 5. Proposed architecture

Keep the browser extension and Python backend separate.

### A. Browser extension

**Technology:** JavaScript, HTML, CSS, Chrome Extension Manifest V3.

Responsibilities:

- Popup UI for upload, status, and user actions.
- Content script for inspecting supported webpage form controls.
- Background service worker for extension coordination and API requests.
- Review UI for proposed field mappings.
- Autofill logic for user-approved values.
- Clear handling of unsupported controls and errors.

Suggested logical areas:

```text
extension/
  manifest.json
  popup/
  background/
  content/
  review/
  shared/
  assets/
```

Do not put OCR or large NLP processing inside the content script. The extension should communicate with the backend through a clearly defined API client.

### B. Python backend

**Technology:** Python + FastAPI.

Responsibilities:

- Validate uploads and enforce file-size/type limits.
- Manage document-processing jobs.
- Run preprocessing, OCR, classification, extraction, and normalization.
- Return structured extraction results.
- Manage user-confirmed profile values.
- Analyze submitted webpage field metadata.
- Return field-mapping suggestions.
- Create short-lived, user-approved autofill sessions.

Suggested logical areas:

```text
backend/
  app/
    main.py
    api/
    schemas/
    services/
    core/
  document_processing/
    preprocessing/
    ocr/
    classification/
    extraction/
    normalization/
  tests/
  requirements.txt
```

The folder layout may evolve. Keep modules cohesive and avoid unnecessary abstraction.

### C. Research and evaluation

```text
research/
  dataset_cards/
  annotations/
  experiments/
  evaluation/
  reports/
```

Do not commit private identity documents, raw sensitive samples, credentials, API keys, or personally identifiable extracted data.

## 6. Technology choices

Use these as initial candidates, not irreversible decisions:

| Component | Initial choice |
|---|---|
| Browser extension | JavaScript + Manifest V3 |
| Backend API | FastAPI |
| Image preprocessing | OpenCV |
| OCR candidates | PaddleOCR and Tesseract |
| NLP/model integration | Hugging Face Transformers where useful |
| Semantic field matching | Sentence Transformers candidate |
| Data validation | Pydantic |
| Initial database | SQLite |
| Later database option | PostgreSQL |
| Backend tests | Pytest |
| Extension tests | Unit tests plus browser integration tests |

Benchmark OCR candidates on representative Nepali document images before choosing a default. Do not assume that a model supports every Nepali document layout merely because it supports Devanagari text.

Avoid adding a large language model to the critical path unless it solves a demonstrated problem. Prefer deterministic parsing and validation for identity numbers, dates, and other structured fields.

## 7. Canonical data model

Use a common schema across document types. Keep original text, normalized values, confidence, source, and user verification separate.

Illustrative record:

```json
{
  "document_type": "citizenship",
  "fields": {
    "full_name": {
      "original_text": "राम बहादुर शर्मा",
      "normalized_value": "Ram Bahadur Sharma",
      "language": "ne",
      "confidence": 0.94,
      "source": {
        "document_id": "example-document-id",
        "page": 1
      },
      "user_verified": false
    }
  }
}
```

The values above are synthetic examples, not real identity data.

### Suggested canonical field identifiers

Use stable snake_case identifiers, for example:

- `full_name`
- `full_name_ne`
- `full_name_en`
- `date_of_birth_bs`
- `date_of_birth_ad`
- `gender`
- `citizenship_number`
- `national_id_number`
- `passport_number`
- `passport_expiry_date`
- `nationality`
- `permanent_address`
- `temporary_address`
- `province`
- `district`
- `municipality`
- `ward_number`
- `institution_name`
- `qualification`
- `completion_year`

Do not assume all fields exist on all documents. Missing, unreadable, and not-applicable values must be represented distinctly.

### Normalization rules

- Preserve original Nepali digits and text.
- Store normalized digit forms separately.
- Treat BS and AD dates as different values.
- Convert BS to AD only using a verified calendar conversion implementation or authoritative reference data.
- Do not convert dates by subtracting a fixed number of years.
- Transliteration is not translation. Keep the original-script name and allow the user to confirm its Roman spelling.
- Do not silently infer missing address or identity information.
- Keep alternative readings when OCR is ambiguous.

## 8. Form detection and matching

The extension should initially support common HTML controls:

- `input` (including text, email, number, date, and tel where appropriate).
- `textarea`.
- `select`.

Collect only the metadata needed for matching, such as:

- Visible label text.
- Associated `label` text.
- `name`, `id`, `placeholder`, and `autocomplete` attributes.
- Input type and required status.
- Nearby descriptive text when necessary.

Do not collect the webpage's entire text or unrelated user data.

### Matching pipeline

Use a staged approach:

1. Normalize the webpage label (Unicode normalization, whitespace cleanup, known aliases).
2. Apply deterministic Nepali/English label dictionaries.
3. Use semantic similarity only for labels not confidently matched by rules.
4. Check value compatibility with input type and expected format.
5. Return a suggested match with an explanation and confidence.
6. Require user approval before filling.

A high similarity score is not proof that two fields mean the same thing. For example, date of birth, document issue date, and document expiry date must never be treated as interchangeable.

### Conservative behavior

- Never fill a low-confidence match.
- Do not overwrite non-empty fields without explicit user approval.
- Do not interact with hidden, disabled, password, payment, or unrelated sensitive fields.
- Do not bypass CAPTCHAs, access controls, or website security measures.
- Do not click submit buttons or submit forms.
- Dispatch the appropriate input/change events after filling supported controls.
- Show which fields were filled and which were skipped, with reasons.

## 9. API design direction

Possible initial endpoints (adjust as implementation develops):

```text
POST   /documents/upload
POST   /documents/{document_id}/extract
GET    /documents/{document_id}/result
DELETE /documents/{document_id}

GET    /profile
PATCH  /profile

POST   /forms/analyze
POST   /forms/map
POST   /forms/autofill-session
DELETE /forms/autofill-session/{session_id}
```

Use Pydantic request/response schemas. Validate every request. Do not trust document type, field values, or metadata supplied by the client without validation.

Autofill sessions should be short-lived and scoped to the authenticated user and intended page/session. Do not expose unrestricted profile data to arbitrary webpages.

## 10. Dataset and annotation strategy

The research dataset should have separate parts:

### A. Document OCR and extraction set

For each permitted sample, record:

- Sample ID (not a person's identity).
- Document category and template/layout type.
- Script/language.
- Image quality attributes (blur, skew, lighting, resolution).
- Ground-truth text transcription.
- Ground-truth field values.
- Optional bounding boxes.
- Annotation source and consent/permission status.

### B. Form-label matching set

Record:

- Form label text.
- Language.
- Context or field description.
- Canonical field identifier.
- Expected value type.
- Whether the mapping is ambiguous or should be rejected.

### C. End-to-end mapping set

Record:

- Source document field.
- Extracted candidate value.
- Website field label and metadata.
- Correct canonical mapping.
- Expected formatted value.
- Whether user confirmation is mandatory.
- Expected outcome (fill, ask, or skip).

Use synthetic, public specimen material where permitted, or explicitly consented and redacted documents. Never scrape or redistribute private identity documents.

Separate train/validation/test data by person and, where possible, by document template/source to reduce data leakage. Keep a dataset card describing collection, consent, redaction, known limitations, and intended use.

## 11. Evaluation plan

Measure each stage independently and the full workflow.

| Component | Metrics |
|---|---|
| OCR | Character Error Rate (CER), Word Error Rate (WER) |
| Document classification | Accuracy, Macro F1 |
| Field extraction | Precision, Recall, F1 |
| Date and numeral normalization | Exact-match accuracy |
| Form-field matching | Precision, Recall, F1 |
| Autofill | Correct fill rate, incorrect fill rate, skipped-field rate |
| End-to-end task | Successful completion rate and user correction rate |

Report results by document type, language/script, and image-quality group where sample sizes permit. Include error examples and limitations, not just a single aggregate score.

Do not invent benchmark results or claim improvement without a reproducible experiment.

## 12. Privacy and security requirements

Identity documents contain highly sensitive personal information. Treat privacy and security as core requirements, not future enhancements.

Mandatory safeguards:

- Use synthetic, specimen, redacted, or explicitly consented documents during development.
- Explain what data is uploaded, why it is processed, and whether any data is retained.
- Prefer local processing when practical; if a backend or third-party service receives a document, disclose this clearly and obtain consent.
- Use HTTPS outside local development.
- Enforce upload size, MIME type, file signature, and image decoding limits.
- Generate safe server-side filenames; never trust user-provided paths.
- Keep temporary files in controlled locations and delete them after processing according to the retention policy.
- Encrypt stored sensitive data and restrict database access.
- Never log raw document images, full identity numbers, extracted personal values, access tokens, or secrets.
- Do not commit `.env` files, API keys, credentials, or private samples.
- Provide user-controlled document/profile deletion.
- Avoid sending identity documents to external LLM or OCR APIs unless the user has explicitly consented and the service's data handling is understood.
- Keep audit events minimal and avoid recording sensitive field values.

The system may check image quality, format consistency, and cross-document inconsistencies. It must **not** claim to authenticate government documents or determine official validity without an authorized verification source and process.

## 13. Development workflow for the AI coding agent

Before coding:

1. Inspect the existing repository and identify what is already implemented.
2. Read this file and the relevant README.
3. Check the current folder structure, dependencies, and Git status.
4. Identify the smallest end-to-end task that can be implemented and tested.
5. Ask before making destructive changes or introducing paid external services.

While coding:

- Make small, focused changes.
- Follow existing project conventions.
- Prefer clear, typed interfaces and Pydantic schemas.
- Keep OCR and NLP logic out of API route handlers.
- Add tests for parsing, normalization, matching, and security-sensitive behavior.
- Handle errors explicitly; never silently fabricate extracted data.
- Use configuration/environment variables for settings and secrets.
- Add dependencies only when justified.
- Keep documentation in sync with implementation.
- Do not rewrite working modules without a clear reason.

After coding:

1. Run relevant tests and static checks.
2. Report exactly what changed.
3. Report commands run and whether they passed.
4. List known limitations and next steps.
5. Never claim tests passed if they were not run.

If a task is ambiguous, ask one focused question rather than guessing about sensitive data handling or product behavior.

## 14. Coding standards

- Python: follow PEP 8; add type hints to public functions.
- JavaScript: use modern ES modules where compatible with Manifest V3.
- Keep functions small and single-purpose.
- Use descriptive names; avoid unexplained abbreviations.
- Add docstrings/comments for non-obvious logic, not every line.
- Validate inputs at system boundaries.
- Avoid broad exception swallowing.
- Never hardcode secrets, user-specific paths, or production URLs.
- Keep sample data synthetic and clearly labelled.
- Add regression tests for every fixed bug.

## 15. Initial implementation milestones

Work in this order unless the user explicitly changes priorities:

### Milestone 1 — Repository foundation
- Create backend and extension skeletons.
- Add configuration and dependency files.
- Add health-check endpoint.
- Load the extension in a local browser.

### Milestone 2 — One-document OCR vertical slice
- Add upload validation.
- Add OpenCV preprocessing.
- Integrate an OCR baseline.
- Return extracted text.
- Add a small synthetic test fixture.

### Milestone 3 — Structured extraction and review
- Define canonical schema.
- Extract fields for one citizenship layout.
- Preserve original and normalized values.
- Build user review/correction UI.

### Milestone 4 — Demo webpage and autofill
- Create a local demo form with Nepali and English labels.
- Detect supported controls.
- Match fields using rules first.
- Require confirmation.
- Fill approved values without submitting the form.

### Milestone 5 — Second document type and research evaluation
- Add one additional document category.
- Build a small labelled evaluation set.
- Compare OCR and field-matching approaches.
- Record limitations and results.

### Milestone 6 — Security and documentation
- Review retention and deletion behavior.
- Check logs and repository for sensitive data.
- Add setup instructions, screenshots, demo workflow, and dataset card.

## 16. Definition of done for the MVP

The MVP is not complete until all of the following work:

- [ ] User can upload a permitted sample document.
- [ ] Backend validates the upload.
- [ ] OCR extracts text from the sample.
- [ ] At least one document type produces structured candidate fields.
- [ ] Original and normalized values are both preserved.
- [ ] User can correct and confirm extracted values.
- [ ] Extension detects supported fields on a local demo webpage.
- [ ] Nepali and English labels can be matched for the tested cases.
- [ ] User can review proposed mappings.
- [ ] Only approved fields are filled.
- [ ] Existing non-empty fields are not silently overwritten.
- [ ] The extension never submits the form.
- [ ] Tests cover core normalization and matching behavior.
- [ ] No private identity documents or secrets are committed.
- [ ] README explains setup, limitations, privacy, and demo steps.

## 17. Guidance on project claims

Use accurate wording in code, documentation, demos, and proposals:

- Say “OCR-based extraction” rather than “official identity verification.”
- Say “suggested field mapping” rather than “understands every website.”
- Say “supports tested document layouts” rather than “supports all Nepali documents.”
- Say “candidate transliteration” rather than “official English spelling.”
- Publish measured performance only with the dataset, evaluation method, and limitations.

## 18. First task for the coding agent

When this repository is first opened, do not immediately generate the entire application.

First:

1. Inspect the repository and report its current state.
2. Propose a minimal folder structure consistent with this document.
3. Identify the first vertical slice: FastAPI health check + extension popup + local demo form.
4. List the exact files to create or modify.
5. Implement only that foundation after the user approves the plan, unless the user has explicitly asked you to proceed without approval.

The goal is a reliable, testable project developed incrementally—not a large scaffold full of placeholder code.
