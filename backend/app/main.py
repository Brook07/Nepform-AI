"""FastAPI application for local development."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.documents import router as documents_router
from app.api.forms import router as forms_router
from app.api.ocr import router as ocr_router
from app.api.profile import router as profile_router

app = FastAPI(title="NepForm AI", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8080", "http://localhost:8080"],
    allow_origin_regex=r"^(moz-extension|chrome-extension)://[^/]+$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.include_router(documents_router)
app.include_router(profile_router)
app.include_router(forms_router)
app.include_router(ocr_router)


@app.get("/", include_in_schema=False)
async def home_redirect() -> RedirectResponse:
    """Open the standalone OCR testing playground at the backend root."""
    return RedirectResponse(url="/ocr-playground/", status_code=307)


@app.get("/ocr-playground", include_in_schema=False)
async def ocr_playground_redirect() -> RedirectResponse:
    """Serve the playground at its canonical trailing-slash path."""
    return RedirectResponse(url="/ocr-playground/", status_code=307)


app.mount(
    "/review",
    StaticFiles(directory=Path(__file__).resolve().parent / "static" / "review", html=True),
    name="review-ui",
)
app.mount(
    "/ocr-playground",
    StaticFiles(directory=Path(__file__).resolve().parent / "static" / "ocr-playground", html=True),
    name="ocr-playground-ui",
)


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Report whether the backend process is responding."""
    return {"status": "ok", "service": "NepForm AI backend"}
