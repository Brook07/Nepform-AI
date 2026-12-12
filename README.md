# NepForm AI

NepForm AI is a local research prototype that turns a citizenship specimen image into user-reviewed candidate information and helps fill selected fields on a webpage after explicit approval. It combines OpenCV, pretrained PaddleOCR, deterministic extraction, a local SQLite profile, bilingual form-label matching, and a Manifest V3 browser extension. It does not train a custom model or submit forms.

> **Prototype and privacy note:** The backend is single-user, unauthenticated, and stores unencrypted profile data in SQLite. Run it on localhost and use synthetic, specimen, redacted, or explicitly consented documents only.

## What is implemented

- **Citizenship OCR:** `POST /documents/upload` accepts JPEG/PNG, checks MIME type and file signature, caps uploads at 10 MB and decoded images at 40 megapixels, preprocesses with OpenCV, and runs PaddleOCR with `lang="ne"`.
- **Structured candidates:** Rule-based Nepali/English label parsing extracts tested citizenship fields. Original OCR text, normalized values, OCR confidence when available, field status, and source-line provenance remain separate. Nepali digits are normalized; BS and AD dates are not converted.
- **Review and local profile:** The review page lets users inspect/edit candidates, confirm fields individually, save confirmed fields to SQLite, and delete profile/document data. Image bytes are not retained.
- **Form inspection and matching:** After the user clicks **Inspect this tab**, the extension collects visible control metadata for supported inputs, textareas, and selects. The API applies deterministic aliases first and the local multilingual Sentence Transformers model to uncertain labels. It returns per-field suggestions, compatibility, score, and explanation.
- **User-approved filling:** The popup lets users reject, edit, and approve fields. Replacing a non-empty value needs a separate explicit approval. Only approved values are sent to the isolated content script for that tab. Hidden, disabled, sensitive, incompatible, and unsupported controls are skipped. The extension never submits a form.
- **Research evaluation:** Synthetic OCR, extraction, and bilingual field-matching evaluation scripts and aggregate-only result files are in `backend/research/`. See the [dataset card](backend/research/DATASET_CARD.md).

## Architecture

```mermaid
flowchart LR
  U[User] --> R[Citizenship review page]
  R -->|image upload| A[FastAPI]
  A --> P[OpenCV preprocessing]
  P --> O[PaddleOCR]
  O --> X[Rule-based extraction]
  X --> D[(Local SQLite)]
  U -->|review and confirm| D
  W[Current webpage] -->|user clicks Inspect| E[Extension popup/content script]
  E -->|field metadata only| M[POST /forms/match]
  D --> M
  M --> Q[Dictionary then local semantic model]
  Q -->|suggestions and matched candidates| E
  U -->|explicitly approved values only| E
  E -->|fill selected controls; no submit| W
```

The semantic model runs locally. Model/package downloads may contact Hugging Face or PyPI during setup; document images and OCR/profile values are not sent to a hosted model service by this implementation. The extension sends only form metadata to the localhost API and sends only user-approved values to the current page.

## Technology

| Area | Implementation |
|---|---|
| API | Python 3.12 recommended, FastAPI, Pydantic |
| Image pipeline | OpenCV 4.10, NumPy |
| OCR | PaddleOCR 3.2, PaddlePaddle 3.2 CPU |
| Structured extraction | Python rules, regex, Nepali digit normalization |
| Persistence | SQLite, one local profile, user-controlled deletion |
| Semantic matching | Sentence Transformers `paraphrase-multilingual-MiniLM-L12-v2`, lazy-loaded locally |
| Browser extension | JavaScript, HTML, CSS, Chrome Manifest V3 |
| Automated tests | Pytest and Node's built-in test runner |

No LLM integration, custom model training, user authentication, multiple document types, semantic field extraction, or automatic form submission is implemented.

## Setup

Python 3.12 is recommended for the pinned PaddlePaddle CPU runtime. From the repository root:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-ocr.txt
```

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

- Health check: <http://127.0.0.1:8000/health>
- Citizenship upload/review: <http://127.0.0.1:8000/review/>
- API documentation: <http://127.0.0.1:8000/docs>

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
3. Visit <http://127.0.0.1:8080/demo/> and open the NepForm AI popup.
4. Click **Inspect this tab**, review each suggestion, edit or reject it as appropriate, and approve only the fields to fill.
5. Explicitly approve any replacement of an existing non-empty field.

The extension has `activeTab` and `scripting` permissions and host access to the local backend. It inspects a page only after the user clicks the button. The local demo begins blank and uses synthetic values. No browser-driven integration test against live sites has been run.

## API

| Method and route | Purpose |
|---|---|
| `GET /health` | Backend health |
| `POST /documents/upload` | Validate image, preprocess, OCR, extract candidates, and persist OCR result |
| `GET /documents` | List local document metadata |
| `GET /documents/{document_id}` | Read an extraction result |
| `PATCH /documents/{document_id}/fields/{field_key}` | Edit and/or confirm a candidate field |
| `DELETE /documents/{document_id}` | Delete source document result and linked profile values |
| `GET /profile` | Read the single local confirmed profile |
| `POST /profile/confirm` | Store confirmed fields from selected documents |
| `DELETE /profile` | Delete the local profile; source documents remain until separately deleted |
| `POST /forms/analyze` | Validate/echo allowed form metadata and skipped counts; stores nothing |
| `POST /forms/match` | Match current form metadata to confirmed profile fields; returns suggestions to the extension popup; stores nothing |

There is no separate fill API: the extension content script fills only the values the user has explicitly approved in the popup.

## Evaluation results

All evaluation fixtures are synthetic. OCR images are two source specimens and twelve generated quality variants; variants of the same source are correlated and are not independent documents. Evaluation scripts and results are in `backend/research/`.

### PaddleOCR

Actual CPU inference used PaddlePaddle 3.2.0, PaddleOCR 3.2.0, OpenCV 4.10.0, `PP-OCRv3_mobile_det`, and `devanagari_PP-OCRv3_mobile_rec`, with the upload preprocessing pipeline.

| OCR metric | Result |
|---|---:|
| Synthetic images | 14, derived from 2 source images |
| Mean CER | 38.48% |
| Mean WER | 76.03% |
| Micro CER / WER | 37.53% / 75.76% |
| Clean-image mean CER / WER | 37.06% / 79.44% |
| 2.5-degree rotated-image mean CER | 47.77% |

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

| Matcher | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Dictionary only | 53.85% | 100% | 50.00% | 66.67% |
| Dictionary plus semantic fallback | 76.92% | 100% | 75.00% | 85.71% |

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

Latest run: **32 backend tests passed** under both Python 3.12 and Python 3.14; **6 extension test cases passed** across two files. JavaScript syntax checks and `git diff --check` also passed. The automated upload/API workflow stubs OCR; real PaddleOCR and Sentence Transformers inference are evaluated separately as described above. The extension has unit-level tests but no real-browser site integration test.

## Data handling, safety, and limitations

- The database is local, unauthenticated, and unencrypted. Do not expose the API to a network or use it for multiple users.
- Uploaded images are processed in memory and not retained by the upload endpoint. OCR text and profile values remain in SQLite until explicitly deleted.
- Deleting a document removes profile values sourced from that document. Deleting the profile leaves saved source OCR documents for separate deletion.
- Only confirmed profile fields are eligible for matching. The API returns per-field suggestions, not the entire profile. The extension sends only explicitly approved values to the current tab.
- OCR and matching candidates may be wrong. Always check the original image and webpage field before filling.
- Only one citizenship-oriented layout family is covered by extraction rules. Other documents and arbitrary citizenship layouts are not supported or evaluated.
- BS and AD dates remain separate; no calendar conversion is implemented. Transliteration is not performed.
- The project does not authenticate government documents, verify legal identity, train a custom model, or use an LLM in this pipeline.
- Form matching metrics use a small hand-written label set. Autofill behavior has unit tests, but real browser and live-site compatibility remains unverified.

For dataset composition and intended use, see [the research dataset card](backend/research/DATASET_CARD.md). The detailed implementation and evaluation handover is [the technical development report](docs/NepForm_AI_Technical_Development_Report.pdf).
