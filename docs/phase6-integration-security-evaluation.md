# Phase 6 Integration, Security, and Evaluation Audit

Date: 2026-12-13

## Integration status

The existing vertical slice is retained: image upload and validation, OpenCV preprocessing, OCR and structured extraction, document review/correction, explicit profile approval, form-field analysis, and user-approved extension filling. The API workflow test uses a generated synthetic PNG and exercises upload, review, verification, profile approval, form matching, and profile deletion. OCR, extraction, matching, and extension behavior also have focused unit tests.

The browser extension does not submit forms. It requests page inspection only after a user action, restricts filling to supported visible controls, skips sensitive controls, preserves existing values unless explicitly authorized, and provides undo for values it fills. Profile suggestions are limited to verified profile values. The extension keeps those values in memory rather than browser storage.

## Security findings and current limits

- Uploads are limited to JPEG/PNG, 10 MiB, and 40 megapixels; content signatures and successful image decoding are checked. The original uploaded image is retained in local SQLite for document review.
- API keys for hosted extraction are read on the backend. Extracted values and credentials are not intentionally logged.
- The current service has no authentication or per-user ownership. Its SQLite profile is a single local profile, and any local process able to call the service may read or alter it. CORS only constrains browser origins; it is not authentication. Keep the service bound to loopback and do not expose it to a network or shared machine.
- SQLite document images and extracted personal data are not encrypted at rest. There is no account-level deletion/retention policy. Deleting the profile is supported, but this is not a substitute for authenticated multi-user document ownership.
- The frontend/backend workflow is implemented with FastAPI, Pydantic, and SQLite. The generic AGENTS.md header mentions Django/React for another project; those technologies are not present here and were not introduced as part of this incremental phase.

Authentication, multi-user isolation, encryption at rest, and a configurable retention policy remain release blockers for any shared or internet-facing deployment. Introducing them requires a deliberate identity and database migration design, not a permissive shared API token.

## Evaluation results

The checked-in structured extraction/form-matching results and historical OCR baseline are synthetic evaluations, not real identity-document performance claims. A current Tesseract smoke check is documented in README; it does not report an accuracy metric:

| Component | Dataset | Result | Limitation |
|---|---:|---:|---|
| Historical PaddleOCR baseline | 14 images derived from two synthetic citizenship specimens | micro CER 0.3753; micro WER 0.7576 | Archived pre-Tesseract data; not a result for the current OCR engine |
| Citizenship rule extraction | 3 synthetic OCR-line cases, 27 expected fields | exact-match accuracy 1.00 | Tests labelled OCR lines, not arbitrary image extraction; tiny authored set |
| Bilingual form matching | 26 synthetic labels | accuracy 0.7692, precision 1.00, recall 0.75 with dictionary + semantic matcher | Hand-authored set based on the same small field taxonomy; optimistic and not independent |

No end-to-end real-document score or latency benchmark is claimed. The dataset card explains sample generation and limitations. Ground-truth personal data is not included in aggregate evaluation outputs.

## Verification performed

- Backend: `./.venv-paddle312/bin/python -m pytest -q` from `backend/` — 89 passed after the Tesseract switch.
- Extension: `node --test extension/tests/*.test.cjs` — all five test files passed (20 individual test cases).
- JavaScript syntax checks passed for the popup and background scripts.
- A Firefox manual browser run was not completed: `geckodriver` is not installed in the environment. Browser-level compatibility, live-site behavior, and real user interaction still need manual verification.

Automated tests mock hosted model calls and do not require API credentials.

## Operational commands

From `backend/`:

```sh
python -m uvicorn app.main:app --reload
python -m pytest -q
```

From the repository root:

```sh
node --test extension/tests/*.test.cjs
node extension/scripts/build-firefox.mjs
```

Load the built Firefox extension through `about:debugging#/runtime/this-firefox`. Use synthetic or consented samples only. Bind the backend to loopback for local development; do not expose it to a network until authentication, per-user authorization, and storage protections are implemented.
