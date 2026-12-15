# NepForm AI

A local document review app for Nepali identity documents. The browser UI is plain HTML, CSS, and JavaScript. FastAPI validates uploads, runs Nepali/English OCR, asks local Qwen through LM Studio to refine OCR and extract fields, and saves only values explicitly approved by the user to SQLite.

## Install

Install Python 3.11 or newer. On Ubuntu/Debian, install Tesseract and Nepali/English language data with:

```bash
sudo apt update
sudo apt install -y tesseract-ocr tesseract-ocr-nep tesseract-ocr-eng
```

In LM Studio, load the configured Qwen vision model and start its OpenAI-compatible server at `http://localhost:1234/v1`.

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
python -m pip install -r backend/requirements.txt
cp .env.example .env                # Skip if your existing .env is configured
```

Start the web application:

```bash
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The `/health` endpoint reports backend status.

## Workflow

1. Select a document type or choose automatic detection.
2. Drop or select a JPG, PNG, or PDF (maximum 10 MB). PDFs are previewed as PDFs and the first page is used for extraction.
3. Consent to local processing. OCR and image-assisted refinement run through local Tesseract and LM Studio Qwen; no cloud AI provider is used.
4. Compare the original OCR, source image, evidence, confidence, and extracted fields. Edit and verify fields individually.
5. Approve the values you verified. Unapproved values are not added to the SQLite profile.

The existing local database stays at `backend/data/nepform.sqlite3`; set `NEPFORM_DB_PATH` in `.env` only if you want a different location. Uploaded images/PDFs and extraction records remain local until deleted. This prototype has no login or encryption; keep it bound to loopback and use documents you are authorized to process.

## Configuration

`.env` supports `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL`. Defaults are `http://localhost:1234/v1` and `lmstudio-community/qwen2.5-vl-3b-instruct`. The LM Studio API key is a local placeholder and is not a cloud credential.
