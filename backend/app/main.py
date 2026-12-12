"""FastAPI application for local development."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.documents import router as documents_router
from app.api.forms import router as forms_router
from app.api.profile import router as profile_router

app = FastAPI(title="NepForm AI", version="0.1.0")
app.include_router(documents_router)
app.include_router(profile_router)
app.include_router(forms_router)
app.mount(
    "/review",
    StaticFiles(directory=Path(__file__).resolve().parent / "static" / "review", html=True),
    name="review-ui",
)


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Report whether the backend process is responding."""
    return {"status": "ok", "service": "NepForm AI backend"}
