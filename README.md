# NepForm AI

NepForm AI is a research prototype for turning a citizenship specimen image into user-reviewed candidate information and filling selected webpage fields after explicit approval. The Firefox/Chrome extension sends an image to the local FastAPI backend, which forwards it to Google Gemini for structured visual extraction. A separate local research endpoint combines OpenCV, pretrained PaddleOCR, deterministic extraction, a local SQLite profile, and bilingual form-label matching. It does not train a custom model or submit forms.

> **Prototype and privacy note:** Gemini receives the selected image for extraction after the user checks the consent box. The key stays in the local backend. The Gemini extension endpoint does not store the image or extraction on the server; reviewed candidates remain in browser session storage for up to 15 minutes. The separate PaddleOCR/profile backend is single-user, unauthenticated, and stores unencrypted profile data in SQLite. Use synthetic, specimen, redacted, or explicitly consented documents only.

## What is implemented

- **Citizenship OCR:** `POST /documents/upload` accepts JPEG/PNG, checks MIME type and file signature, caps uploads at 10 MB and decoded images at 40 megapixels, preprocesses with OpenCV, and runs PaddleOCR with `lang="ne"`.
- **Structured candidates:** Rule-based Nepali/English label parsing extracts tested citizenship fields. Original OCR text, normalized values, OCR confidence when available, field status, and source-line provenance remain separate. Nepali digits are normalized; BS and AD dates are not converted.
- **Review and local profile:** The review page lets users inspect/edit candidates, confirm fields individually, save confirmed fields to SQLite, and delete profile/document data. Image bytes are not retained.
- **Gemini extraction:** `POST /documents/extract` validates JPEG/PNG uploads and sends the image in memory to Gemini's multimodal `generateContent` API. The extraction schema covers citizenship certificates and National Identity Cards, with an `other` classification for unsupported images. Gemini returns schema-constrained candidate fields; original visible values are preserved and normalized locally. Confidence is left unset because the model score is not calibrated. Results require user review.
- **Extension:** The MV3 popup supports document selection, an explicit Google processing consent checkbox, editable extraction review, on-demand visible field inspection, deterministic suggestions, and one-click filling of all matched document values. Unmatched fields stay untouched. Hidden, disabled, sensitive, and unsupported controls are skipped. Non-empty webpage fields require explicit overwrite approval. The extension never submits forms.
- **Research evaluation:** Synthetic OCR, extraction, and bilingual field-matching evaluation scripts and aggregate-only result files are in `backend/research/`. See the [dataset card](backend/research/DATASET_CARD.md).

## Architecture

```mermaid
flowchart LR
  U[User] -->|document and review| E[MV3 extension popup]
  E -->|consented image over localhost| A[Local FastAPI backend]
  A -->|GEMINI_API_KEY stays server-side| G[Google Gemini]
  U -->|review candidate values| E
  W[Current webpage] -->|user clicks scan| E
  E -->|visible form metadata| C[Extension service worker and content script]
  C --> Q[Conservative local field matching]
  Q -->|suggestions| E
  U -->|explicit approval| E
  E -->|fill approved controls; no submit| W
  L[Existing local OCR backend and OCR research]
```

The extension targets `http://127.0.0.1:8000/documents/extract`. The local backend sends image bytes to Google Gemini only after the user consents in the popup. The key is loaded from the repository-root `.env` file and is never sent to the browser. The Gemini route does not persist uploaded images or returned candidate values.

## Technology

| Area                  | Implementation                                                                       |
| --------------------- | ------------------------------------------------------------------------------------ |
| API                   | Python 3.12 recommended, FastAPI, Pydantic                                           |
| Image pipeline        | OpenCV 4.10, NumPy                                                                   |
| OCR                   | PaddleOCR 3.2, PaddlePaddle 3.2 CPU                                                  |
| Structured extraction | Python rules, regex, Nepali digit normalization                                      |
| Persistence           | SQLite, one local profile, user-controlled deletion                                  |
| Semantic matching     | Sentence Transformers `paraphrase-multilingual-MiniLM-L12-v2`, lazy-loaded locally |
| Browser extension     | JavaScript modules, HTML, CSS, Chrome Manifest V3                                    |
| Automated tests       | Pytest and Node's built-in test runner                                               |

No LLM integration, custom model training, user authentication, multiple document types, semantic field extraction, or automatic form submission is implemented.

## Setup

Python 3.12 is recommended for the pinned PaddlePaddle CPU runtime. From the repository root:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-ocr.txt
```

Set the Gemini key in the repository-root `.env` file as `GEMINI_API_KEY=your_key`. Keep this file private; it is ignored by Git. The default model is `gemini-3.6-flash`; set `GEMINI_MODEL` in `.env` to choose another model available to your key.

Install CPU-only PyTorch and the optional multilingual similarity dependency for semantic fallback. Exact dictionary matches work without this optional dependency; uncertain labels return HTTP 503 if the model cannot be loaded.

```bash
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch
python -m pip install -r requirements-semantic.txt
```

PaddleOCR and Sentence Transformers download pretrained weights on first use. To keep caches in a temporary location during local development, set `PADDLE_PDX_CACHE_HOME` and `HF_HOME` as shown in the evaluation commands below. The configured Sentence Transformers model is pretrained and is not fine-tuned for NepForm AI.

## Run the application

From `backend/`, with the virtual environment active:

```bash
uvicorn app.main:app --reload
```

The API listens on `http://127.0.0.1:8000` by default. Open:

- Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- Citizenship upload/review: [http://127.0.0.1:8000/review/](http://127.0.0.1:8000/review/)
- API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

OCR/profile storage uses `backend/data/nepform.sqlite3` by default. Set `NEPFORM_DB_PATH` to use another local database. The API does not store uploaded image bytes. Extracted OCR lines and candidates persist until the user deletes their document or profile.

### Upload a specimen

From another terminal, provide a synthetic or otherwise permitted image:

```bash
curl -X POST http://127.0.0.1:8000/documents/upload \
  -F "file=@backend/research/fixtures/synthetic_citizenship.png;type=image/png"
```

The response has `document_id`, `document_type`, `raw_ocr_text` (text and available confidence), and a `fields` object. It does **not** return an `extracted_text` property. Review all candidates against the source image before confirming them.

### Load the browser extension and demo

In a separate terminal from the repository root, serve the local demo:

```bash
python3 -m http.server 8080
```

Then:

1. Open `chrome://extensions` in Chromium and enable Developer mode.
2. Choose **Load unpacked** and select the repository's `extension/` directory.
3. Visit [http://127.0.0.1:8080/demo/](http://127.0.0.1:8080/demo/) and open the NepForm AI popup.
4. Select a JPEG/PNG image, check the Google Gemini consent box, and choose **Upload and extract**. Review the returned candidates before continuing. Keep the backend running while using the extension.

The extension requests `activeTab`, `scripting`, and `storage` for user-triggered page access and temporary reviewed-field state. Its only host permission is the local backend at `127.0.0.1:8000`. Chrome loads the `extension/` folder directly. For Firefox, run `node extension/scripts/build-firefox.mjs`, then load `build/nepform-firefox/manifest.json` through `about:debugging#/runtime/this-firefox`; clicking the NepForm AI toolbar button opens the persistent sidebar. The sidebar keeps a minimum-height layout as workflow steps change so it does not collapse after upload. Page inspection happens only after the user clicks the scan button. No browser-driven integration test against live sites has been run.

## API

| Method and route                                      | Purpose                                                                                                             |
| ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `POST /documents/extract`                            | Validate JPEG/PNG, send the image to Gemini for structured candidate extraction, and return without server-side persistence |
| `GET /health`                                       | Backend health                                                                                                      |
| `POST /documents/upload`                            | Validate image, preprocess, OCR, extract candidates, and persist OCR result                                         |
| `GET /documents`                                    | List local document metadata                                                                                        |
| `GET /documents/{document_id}`                      | Read an extraction result                                                                                           |
| `PATCH /documents/{document_id}/fields/{field_key}` | Edit and/or confirm a candidate field                                                                               |
| `DELETE /documents/{document_id}`                   | Delete source document result and linked profile values                                                             |
| `GET /profile`                                      | Read the single local confirmed profile                                                                             |
| `POST /profile/confirm`                             | Store confirmed fields from selected documents                                                                      |
| `DELETE /profile`                                   | Delete the local profile; source documents remain until separately deleted                                          |
| `POST /forms/analyze`                               | Validate/echo allowed form metadata and skipped counts; stores nothing                                              |
| `POST /forms/match`                                 | Match current form metadata to confirmed profile fields; returns suggestions to the extension popup; stores nothing |

There is no separate fill API: the extension content script fills only the values the user has explicitly approved in the popup.

## Evaluation results

All evaluation fixtures are synthetic. OCR images are two source specimens and twelve generated quality variants; variants of the same source are correlated and are not independent documents. Evaluation scripts and results are in `backend/research/`.

### PaddleOCR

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

Run or reproduce the image evaluation from `backend/`:

```bash
PADDLE_PDX_CACHE_HOME=/tmp/nepform-paddlex-cache python research/generate_ocr_variants.py
PADDLE_PDX_CACHE_HOME=/tmp/nepform-paddlex-cache python research/evaluate_ocr_dataset.py \
  --output research/evaluation/ocr_dataset_metrics.json
```

The output contains aggregate error metrics and sample-quality labels; it does not persist OCR predictions or transcriptions.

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

Before the Gemini integration, **32 backend tests passed** under both Python 3.12 and Python 3.14. The latest extension regression suite has **15 passing Node tests across four files**, covering field population, re-identification after rerender, and background/content messaging. Firefox browser-level verification remains pending: Firefox 161 segfaulted in headless mode in this environment, and geckodriver is not installed. Real PaddleOCR and Sentence Transformers inference are evaluated separately as described above.

## Data handling, safety, and limitations

- The database is local, unauthenticated, and unencrypted. Do not expose the API to a network or use it for multiple users.
- When `DEEPSEEK_API_KEY` is configured, `/documents/extract` runs OCR locally and sends the extracted text to DeepSeek for classification and structuring; the image is not sent to DeepSeek. Otherwise it uses the configured Gemini image extraction path. Candidate values in the extension remain in session storage for up to 15 minutes. The separate PaddleOCR `/documents/upload` route stores OCR text and profile values in SQLite until explicitly deleted.
- Deleting a document removes profile values sourced from that document. Deleting the profile leaves saved source OCR documents for separate deletion.
- The extension uses only non-empty values from the reviewed document candidates. One click fills all suggested matches; unmatched fields stay untouched. Non-empty webpage fields remain protected unless the user explicitly approves overwriting them.
- OCR and matching candidates may be wrong. Always check the original image and webpage field before filling.
- Only one citizenship-oriented layout family is covered by extraction rules. Other documents and arbitrary citizenship layouts are not supported or evaluated.
- BS and AD dates remain separate; no calendar conversion is implemented. Transliteration is not performed.
- The project does not authenticate government documents, verify legal identity, train a custom model, or use an LLM in this pipeline.
- Form matching metrics use a small hand-written label set. Autofill behavior has unit tests, but real browser and live-site compatibility remains unverified.

For dataset composition and intended use, see [the research dataset card](backend/research/DATASET_CARD.md). The detailed implementation and evaluation handover is [the technical development report](docs/NepForm_AI_Technical_Development_Report.pdf).
