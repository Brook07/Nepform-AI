"""FastAPI application serving the NepForm single-page frontend and API."""

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response

from app.routes.documents import router as documents_router
from app.routes.ocr import router as ocr_router
from app.routes.profile import router as profile_router

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

app = FastAPI(title="NepForm AI", version="1.0.0")
app.include_router(documents_router)
app.include_router(profile_router)
app.include_router(ocr_router)


@app.get("/health", include_in_schema=False)
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "NepForm AI"}


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def home() -> str:
    return (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/css/style.css", include_in_schema=False)
async def stylesheet() -> Response:
    return Response((FRONTEND_DIR / "css" / "style.css").read_bytes(), media_type="text/css")


@app.get("/js/app.js", include_in_schema=False)
async def javascript() -> Response:
    return Response((FRONTEND_DIR / "js" / "app.js").read_bytes(), media_type="text/javascript")


@app.get("/assets/{asset_path:path}", include_in_schema=False)
async def asset(asset_path: str) -> Response:
    root = (FRONTEND_DIR / "assets").resolve()
    path = (root / asset_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404)
    return Response(path.read_bytes(), media_type=mimetypes.guess_type(path.name)[0])
