"""Minimal FastAPI application for local development."""

from fastapi import FastAPI

app = FastAPI(title="NepForm AI", version="0.1.0")


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Report whether the backend process is responding."""
    return {"status": "ok", "service": "NepForm AI backend"}
