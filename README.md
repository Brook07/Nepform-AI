# NepForm AI

NepForm AI is a research-oriented project exploring how people in Nepal can reduce repetitive form filling. The long-term direction combines document text extraction, user-reviewed profiles, and carefully approved browser form assistance. This repository currently contains only the Milestone 1 foundation: a FastAPI health endpoint, a Chromium popup connection check, and a standalone bilingual demo form. It does not process documents or fill forms.

## Prerequisites

- Python 3.10 or later
- pip and Python's `venv` module
- Chromium or another Chromium-based browser that supports Manifest V3

## Backend setup

From the repository root, create and activate a virtual environment, then install the backend dependencies:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run the backend

With the virtual environment active and the shell in `backend/`:

```bash
uvicorn app.main:app --reload
```

The health endpoint is at <http://127.0.0.1:8000/health>. It returns a small status response and accepts no identity information.

## Load the extension in Chromium

1. Start the backend as described above.
2. In Chromium, open `chrome://extensions`.
3. Turn on **Developer mode**.
4. Select **Load unpacked** and choose this repository's `extension/` directory.
5. Open the NepForm AI extension popup. It checks `http://127.0.0.1:8000/health` and displays whether the backend is reachable. Use **Check connection** to retry.

The extension requests access only to the local backend origin for this development check. It does not inspect webpages or send personal information.

## Open the demo webpage

Open `demo/index.html` directly in a browser, or, from the repository root in a separate terminal, serve the files locally:

```bash
python3 -m http.server 8080
```

Then visit <http://127.0.0.1:8080/demo/>. The form fields are blank; use synthetic values only if trying the form. The demo has no backend connection and does not implement autofill.

## Run tests

Activate the backend virtual environment if needed, then run:

```bash
cd backend
python -m pytest
```

The current test checks the `/health` response through an in-process ASGI test client.

## Current limitations and privacy

This is an early local development scaffold. It has no OCR, AI/ML, database, authentication, upload handling, document processing, profile storage, form detection, or autofill. Do not use real identity information in development. No personal data should be entered into or sent by this foundation; future document processing must add explicit consent, validation, retention, deletion, and secure handling before use.
