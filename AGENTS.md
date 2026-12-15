# NepForm AI development notes

NepForm AI is a standalone web application with a plain HTML/CSS/JavaScript frontend in `frontend/` and a FastAPI backend in `backend/`. Keep processing local through Tesseract and LM Studio Qwen. There is no browser extension and no cloud AI integration.

Preserve original OCR text and source images; treat model output as unverified candidate data. Require user review and explicit approval before storing values in the local profile. Do not fabricate identity information or commit private documents, extracted personal data, or secrets.

Keep existing SQLite data at `backend/data/nepform.sqlite3` intact. Make focused changes and preserve API/schema behavior. Start from the repository root with `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload`; the app serves the review UI at `/`.
