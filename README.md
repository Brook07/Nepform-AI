# NepForm AI

NepForm AI is a research prototype for turning identity-document images into user-reviewed candidate information and filling selected webpage fields after explicit approval. The OCR playground uses the local LM Studio OpenAI-compatible server with a configurable vision model for Nepali and English text transcription after per-upload consent. The separate document workflow uses local Tesseract OCR and its configured extraction provider; the Firefox extension requests suggestions based on verified profile values. The backend also provides OpenCV preprocessing, deterministic extraction, a local SQLite profile, and bilingual form-label matching. It does not train a custom model or submit forms.

> **Prototype and privacy note:** The OCR playground resizes the selected image and sends it to the local LM Studio server after consent; the playground does not save uploads or send them to a cloud OCR service. Configure `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL` in `.env`. The separate `/documents/extract` and review workflows still use the provider selected by `EXTRACTION_PROVIDER`; review that setting before processing sensitive documents. The backend is single-user, unauthenticated, and stores unencrypted data. The extension does not persist profile values in browser storage. Use synthetic, specimen, redacted, or explicitly consented documents only.

## What is implemented

- **Citizenship OCR:** `POST /documents/upload` accepts JPEG/PNG, checks MIME type and file signature, caps uploads at 10 MB and decoded images at 40 megapixels, preprocesses with OpenCV, and runs Tesseract with `lang="nep+eng"`.
- **OCR Playground:** `GET /ocr-playground/` serves a standalone browser tool; `POST /ocr/extract` validates the image, resizes it to at most 1280px on the longest side, JPEG-encodes it at quality 85, and sends it to the configured vision model through the local LM Studio OpenAI-compatible API after explicit consent. It returns Unicode text lines without persisting the upload.
- **Structured candidates:** Rule-based Nepali/English label parsing extracts tested citizenship fields. Original OCR text, normalized values, OCR confidence when available, field status, and source-line provenance remain separate. Nepali digits are normalized; BS and AD dates are not converted.
- **Document review and local profile:** The review page displays the retained source image, raw OCR lines, common fields, and document-specific candidates. Users edit and verify fields individually; approval saves only verified values. Conflicting profile values require explicit replacement confirmation. Document images and data are deleted with the document.
- **Structured AI extraction:** `POST /documents/extract` uses `EXTRACTION_PROVIDER` (`gemma`, `gemini`, or `deepseek`). Gemma mode runs Tesseract locally and sends OCR text, confidence, low-confidence flags, and optional bounding boxes to Google's Gemini API for schema-constrained citizenship, passport, driving-license, or NID extraction. Raw OCR lines are preserved. Extraction confidence is distinct from OCR confidence, and low-confidence or unreadable source text requires review. Gemini and DeepSeek paths remain available.
- **Extension:** The Firefox MV3 popup scans the active page on request, sends visible control metadata to the local `/forms/match` API, and displays suggestions from individually verified profile fields only. Dictionary rules run first; an optional local semantic model handles unfamiliar labels. High-confidence fields can be filled together; medium matches require selection; low-confidence and incompatible controls are blocked. Existing values require explicit overwrite approval. The extension never submits forms and supports undo.
- **Research evaluation:** Synthetic OCR, extraction, and bilingual field-matching evaluation scripts and aggregate-only result files are in `backend/research/`. See the [dataset card](backend/research/DATASET_CARD.md).
- **Phase 6 audit:** Integration coverage, verified synthetic metrics, manual browser test status, and security/deployment limitations are recorded in the [Phase 6 audit](docs/phase6-integration-security-evaluation.md).

## Architecture

```mermaid
flowchart LR
  U[User] -->|document and review| A[Local FastAPI review UI]
  A -->|Gemma OCR text or selected image| G[Configured extraction provider]
  U -->|verified profile values| A
  W[Current webpage] -->|user clicks scan| E
  E -->|visible form metadata| C[Extension service worker and content script]
  C -->|metadata only| A
  A -->|verified profile suggestions| E
  U -->|explicit approval| E
  E -->|fill approved controls; no submit| W
```

The extension uses `http://127.0.0.1:8000/forms/match`. The extraction key stays server-side. `/documents/extract` remains non-persistent; the review UI uses `/documents/review` to retain the image locally until deletion.

## Technology

| Area                  | Implementation                                                                       |
| --------------------- | ------------------------------------------------------------------------------------ |
| API                   | Python 3.12 recommended, FastAPI, Pydantic                                           |
| Image pipeline        | OpenCV 4.10, NumPy                                                                   |
| OCR                   | Tesseract 5 with `nep+eng`, `pytesseract`, OpenCV                                   |
| Structured extraction | Tesseract-grounded Gemma JSON output; deterministic parser remains available         |
| Persistence           | SQLite, one local profile, user-controlled deletion                                  |
| Semantic matching     | Sentence Transformers `paraphrase-multilingual-MiniLM-L12-v2`, lazy-loaded locally |
| Browser extension     | JavaScript modules, HTML, CSS, Firefox/Chrome Manifest V3                             |
| Automated tests       | Pytest and Node's built-in test runner                                               |

No custom model training, user authentication, or automatic form submission is implemented. AI extraction supports the document schemas listed above, but has not been benchmarked against a representative real-document dataset.

## Setup

Install the system Tesseract executable and both trained data packs on EndeavourOS/Arch Linux, then create the Python environment. From the repository root:

```bash
sudo pacman -S --needed tesseract tesseract-data-eng tesseract-data-nep
cd backend
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-ocr.txt
tesseract --list-langs
```

The language list must include `eng` and `nep`. The Python dependency is a wrapper; the system executable and language data are installed separately.

Copy `.env.example` to `.env` in the repository root. The OCR playground defaults to `LOCAL_LLM_BASE_URL=http://localhost:1234/v1` and `LOCAL_LLM_MODEL=qwen2.5-vl-3b-instruct`. Install the Python client with `pip install -r backend/requirements.txt`, open LM Studio, load the vision model, and start its Local Server on port 1234. The OCR playground itself uses no real API key; the OpenAI SDK receives the dummy key `lm-studio`. Keep `.env` private; it is ignored by Git. The separate document extraction flows retain their own `EXTRACTION_PROVIDER` settings.

Install CPU-only PyTorch and the optional multilingual similarity dependency for semantic fallback. Exact dictionary matches work without this optional dependency; uncertain labels return HTTP 503 if the model cannot be loaded.

```bash
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch
python -m pip install -r requirements-semantic.txt
```

Matching thresholds are configurable with `NEPFORM_MATCH_LOW_THRESHOLD`, `NEPFORM_MATCH_MEDIUM_THRESHOLD`, `NEPFORM_MATCH_HIGH_THRESHOLD`, and `NEPFORM_MATCH_AMBIGUITY_MARGIN` in `.env` (each must be between 0 and 1).

Tesseract runs locally and does not download model weights at runtime. The configured Sentence Transformers model for optional form-label matching is pretrained and is not fine-tuned for NepForm AI.

## Run the application

From `backend/`, with the virtual environment active:

```bash
uvicorn app.main:app --reload
```

The API listens on `http://127.0.0.1:8000` by default. Open:

- Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- Citizenship upload/review: [http://127.0.0.1:8000/review/](http://127.0.0.1:8000/review/)
- OCR testing playground: [http://127.0.0.1:8000/ocr-playground/](http://127.0.0.1:8000/ocr-playground/)
- API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### OCR-only playground

Open [http://127.0.0.1:8000/ocr-playground/](http://127.0.0.1:8000/ocr-playground/). Drop or choose a JPG/JPEG/PNG image and preview it. Read the disclosure, check the consent box, and select **Extract Text**. The page calls `POST /ocr/extract`; the backend validates the image (10 MiB and 40 megapixels maximum), scales it to at most 1280px on its longest side, encodes it as JPEG quality 85, and sends the base64 data URL to the selected local LM Studio vision model. The playground does not save uploads or send image content to a cloud provider.

To call it from a terminal, use an image you are permitted to send to the provider and replace the path:

```bash
curl -X POST http://127.0.0.1:8000/ocr/extract \
  -F 'consent=true' \
  -F 'file=@/path/to/consented-image.png;type=image/png'
```

Review/profile storage uses `backend/data/nepform.sqlite3` by default. Set `NEPFORM_DB_PATH` to use another local database. `/documents/review` stores the uploaded image, OCR lines, and extraction in SQLite until the user deletes the document. Existing databases are upgraded additively at startup to add source-image and approval metadata columns.

### Upload a specimen for OCR review

From another terminal, provide a synthetic or otherwise permitted image:

```bash
curl -X POST http://127.0.0.1:8000/documents/review \
  -F "consent=true" \
  -F "file=@backend/research/fixtures/synthetic_citizenship.png;type=image/png"
```

The response has `document_id`, `document_type`, unchanged `raw_ocr_text`, and structured common/document fields. Review all candidates against the source image before confirming them. The route follows `EXTRACTION_PROVIDER`; the review page displays the selected provider's data-sharing disclosure and requires consent. Gemma and DeepSeek use local Tesseract OCR and send text to their configured hosted model; Gemini sends the image to Google. Tesseract and `nep`/`eng` language data must be installed for local OCR providers.

### Structured extraction API

With `EXTRACTION_PROVIDER=gemma`, the same `POST /documents/extract` route runs local OCR, then returns a backward-compatible response containing `document_type`, unchanged `raw_ocr_text`, `extracted_data`, `field_confidence`, `review_required`, and `review_reasons`. Existing `fields`, `common_fields`, and `document_fields` are retained. The route does not persist the result.

```bash
curl -X POST http://127.0.0.1:8000/documents/extract \\
  -F "file=@/path/to/consented-document.png;type=image/png"
```

### Load the browser extension and demo

In a separate terminal from the repository root, serve the local demo:

```bash
python3 -m http.server 8080
```

Then:

1. Open `chrome://extensions` in Chromium and enable Developer mode.
2. Choose **Load unpacked** and select the repository's `extension/` directory.
3. Visit [http://127.0.0.1:8080/demo/](http://127.0.0.1:8080/demo/) and open the NepForm AI Firefox sidebar from the toolbar.
4. In the sidebar, choose **Upload & review a document**, read the provider disclosure, consent, upload a permitted image, verify the extracted fields, and approve them to the profile. Use **Back to form filling** when done.
5. Choose **Scan this page for form fields**, review the profile suggestions and confidence, then fill high-confidence matches or select medium-confidence suggestions. The page is never submitted automatically. The sidebar width can be adjusted by dragging its divider.

The extension requests `activeTab`, `scripting`, and `storage` for user-triggered inspection and the scanned-tab ID. It does not store extracted identity or profile values in browser storage; profile matching requests only the values needed for detected fields. Its only host permission is the local backend at `127.0.0.1:8000`. Chrome loads the `extension/` folder directly. For Firefox, run `node extension/scripts/build-firefox.mjs`, then load `build/nepform-firefox/manifest.json` through `about:debugging#/runtime/this-firefox`; clicking the toolbar button opens the persistent, user-resizable sidebar. Document upload, review, and approval are available in that sidebar. Page inspection happens only after the user clicks scan. No browser-driven integration test against live sites has been run.

## API

| Method and route                                      | Purpose                                                                                                             |
| ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `POST /documents/extract`                            | Validate JPEG/PNG and run the configured extraction provider; Gemma uses local OCR followed by structured extraction |
| `POST /documents/review`                             | Run the selected extraction provider and persist candidate fields and source image after consent                   |
| `GET /documents/config`                              | Return the selected provider and its non-secret data-sharing disclosure                                             |
| `POST /ocr/extract`                                  | Consent-gated Nepali/English OCR via local LM Studio; returns text lines without storing the upload                  |
| `GET /ocr-playground/`                              | Standalone HTML/CSS/JS OCR testing page                                                                             |
| `GET /health`                                       | Backend health                                                                                                      |
| `POST /documents/upload`                            | Validate image, preprocess, OCR, extract candidates, and persist OCR result                                         |
| `GET /documents`                                    | List local document metadata                                                                                        |
| `GET /documents/{document_id}`                      | Read an extraction result                                                                                           |
| `GET /documents/{document_id}/image`                | Retrieve the retained source image without caching                                                                  |
| `PATCH /documents/{document_id}/fields/{field_key}` | Edit and/or confirm a candidate field                                                                               |
| `POST /documents/{document_id}/approve`             | Mark document reviewed and save only individually verified fields; conflicts require explicit replacement          |
| `DELETE /documents/{document_id}`                   | Delete source document result and linked profile values                                                             |
| `GET /profile`                                      | Read the single local confirmed profile                                                                             |
| `PATCH /profile/fields/{field_key}`                 | Edit a verified profile field while retaining source document provenance                                            |
| `POST /profile/confirm`                             | Store confirmed fields from selected documents                                                                      |
| `DELETE /profile`                                   | Delete the local profile; source documents remain until separately deleted                                          |
| `POST /forms/analyze`                               | Validate/echo allowed form metadata and skipped counts; stores nothing                                              |
| `POST /forms/match`                                 | Match current form metadata to confirmed profile fields; returns suggestions to the extension popup; stores nothing |

There is no separate fill API: the extension content script fills only the values the user has explicitly approved in the popup.

## Evaluation results

All evaluation fixtures are synthetic. OCR images are two source specimens and twelve generated quality variants; variants of the same source are correlated and are not independent documents. Evaluation scripts and results are in `backend/research/`.

### Historical PaddleOCR baseline

The following archived PaddleOCR results were recorded before the switch to Tesseract and do not describe the current OCR engine. The old PaddleOCR evaluation scripts require restoring their former Paddle dependencies in a separate environment; current OCR uses Tesseract.

Actual CPU inference used PaddlePaddle 3.2.0, PaddleOCR 3.2.0, OpenCV 4.10.0, `PP-OCRv3_mobile_det`, and `devanagari_PP-OCRv3_mobile_rec`, with the upload preprocessing pipeline.

| OCR metric                        |                           Result |
| --------------------------------- | -------------------------------: |
| Synthetic images                  | 14, derived from 2 source images |
| Mean CER                          |                           38.48% |
| Mean WER                          |                           76.03% |
| Micro CER / WER                   |                  37.53% / 75.76% |
| Clean-image mean CER / WER        |                  37.06% / 79.44% |
| 2.5-degree rotated-image mean CER |                           47.77% |

The experiment shows substantial recognition errors, particularly in Devanagari characters, spacing, and Nepali digits. The rotation comparison also shows deskew weaknesses. These small synthetic results are diagnostic and are not claims of real-document accuracy. WER is especially sensitive to Nepali word segmentation.

Historical PaddleOCR evaluation artifacts remain under `backend/research/evaluation/`; they are retained for provenance and are not reproducible from the current Tesseract-only OCR dependency set.

### Tesseract smoke check

On 2026-12-13, the local Tesseract 5.5.5 installation had both `nep` and `eng` language packs. The current endpoint returned four lines from the repository's synthetic mixed Nepali/English citizenship specimen, five lines from a generated English passport-like image, and five lines from a blurred variant. The blurred output included one visible recognition error (`Given names` was read as `Given nomes`). These are functional smoke checks with synthetic images only; no real citizenship, passport, driving licence, or NID samples were supplied, and no accuracy claim is made.

### Structured extraction

The deterministic parser scored **27/27 exact normalized field values (100%)** on three synthetic bilingual OCR-line cases. Fields covered citizenship number, names, BS birth/issue dates, gender, parent names, permanent address, and issuing authority. This isolates extraction from OCR and does not measure end-to-end image accuracy. The fixture set is small and uses labels known to the parser.

```bash
python research/evaluate_extraction.py \
  --output research/evaluation/extraction_metrics.json
```

### Form matching

The actual local Sentence Transformers inference comparison used 26 hand-written synthetic labels and cosine similarity threshold `0.72` with a top-candidate margin of `0.08`. The score is not a calibrated probability.

| Matcher                           | Accuracy | Precision | Recall |     F1 |
| --------------------------------- | -------: | --------: | -----: | -----: |
| Dictionary only                   |   53.85% |      100% | 50.00% | 66.67% |
| Dictionary plus semantic fallback |   76.92% |      100% | 75.00% | 85.71% |

On the 12 paraphrase labels, semantic matching suggested six correct mappings and abstained on six. It abstained on the one ambiguous and one unrelated label. These results are limited to the hand-written test set and selected thresholds.

```bash
HF_HOME=/tmp/nepform-hf-cache python research/evaluate_form_matching.py \
  --output research/evaluation/form_matching_metrics.json
```

## Tests

From the repository root:

```bash
cd backend
python -m pytest -q
cd ..
node --test extension/tests/*.test.cjs
```

Backend and extension test counts in this document describe the earlier Tesseract state and must be refreshed after running tests for the current tree. Local OCR tests mock LM Studio requests and do not require a running server or installed model. Firefox browser-level verification remains pending: no geckodriver is installed, so the full extension was not manually driven in Firefox. Existing Tesseract samples describe the separate document-processing pipeline and are synthetic checks, not an accuracy evaluation.

## Data handling, safety, and limitations

- The database is local, unauthenticated, and unencrypted. It represents one local workspace, not separate user accounts. Do not expose the API to a network or use it for multiple users; account authentication and per-user authorization are not implemented.
- The extension talks to the local FastAPI service over loopback HTTP. The current application has no login/token authentication or per-user document/profile ownership. Do not expose or share the service; secure multi-user extension access remains unimplemented.
- `/documents/extract` uses `EXTRACTION_PROVIDER`. Gemma mode sends OCR text and metadata to Google; Gemini mode sends the image to Google; DeepSeek mode runs OCR locally and sends text to DeepSeek. `/documents/review` retains the image and extraction locally in SQLite until the document is deleted. The extension holds suggestions only in popup memory for the current review.
- The OCR playground sends resized image bytes only to the local LM Studio service after explicit consent; the playground itself does not persist the uploaded image.
- Deleting a document removes profile values sourced from that document. Deleting the profile leaves saved source OCR documents for separate deletion.
- The extension uses only verified profile values. High-confidence values can be filled together; medium matches require selection, low-confidence matches are blocked, and unmatched fields stay untouched. Non-empty webpage fields remain protected unless the user explicitly approves overwriting them.
- OCR and matching candidates may be wrong. Always check the original image and webpage field before filling.
- Tesseract quality varies with document print, scan resolution, blur, lighting, and layout. It can confuse similar Devanagari characters or numbers; confidence is a recognition signal, not a calibrated probability.
- AI extraction has schemas for citizenship, passport, driving-license, and NID, but has not been benchmarked against a representative real-document dataset. OCR and provider access determine practical coverage.
- BS and AD dates remain separate; no calendar conversion is implemented. Transliteration is not performed.
- The project does not authenticate government documents or verify legal identity. Structured AI output can still be incorrect and must be checked by the user.
- Form matching metrics use a small hand-written label set. Autofill behavior has unit tests, but real browser and live-site compatibility remains unverified.

For dataset composition and intended use, see [the research dataset card](backend/research/DATASET_CARD.md). The detailed implementation and evaluation handover is [the technical development report](docs/NepForm_AI_Technical_Development_Report.pdf).
