"""Upload-to-Qwen playground endpoint tests without external API calls."""

import asyncio

import cv2
import numpy as np
from httpx import ASGITransport, AsyncClient

from app.main import app


def png_bytes() -> bytes:
    image = np.full((80, 180, 3), 255, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    return encoded.tobytes()


def test_filters_out_non_nepali_english_scripts_and_keeps_digits_symbols():
    from app.api.ocr import _filter_supported_text

    assert _filter_supported_text("नाम ABC १२३ - 45% 中文") == "नाम ABC १२३ - 45%"
    assert _filter_supported_text("देवनागरी, English! Русский") == "देवनागरी, English!"
    assert _filter_supported_text("日本語中文") == ""


def test_playground_returns_qwen_text_without_fake_confidence_or_boxes(monkeypatch):
    received = []

    async def transcribe(data, mime):
        received.append((data, mime))
        return ["नाम ABC १२३", "Passport No: P123 中文"]

    monkeypatch.setattr("app.api.ocr.transcribe_document_image", transcribe)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(
                "/ocr/extract",
                files={"file": ("specimen.png", png_bytes(), "image/png")},
                data={"consent": "true"},
            )

    response = asyncio.run(workflow())
    assert response.status_code == 200
    payload = response.json()
    assert payload["extracted_text"] == "नाम ABC १२३\nPassport No: P123"
    assert payload["line_count"] == 2
    assert payload["confidence_available"] is False
    assert payload["bounding_boxes_available"] is False
    assert payload["lines"] == [
        {"text": "नाम ABC १२३", "confidence": None, "low_confidence": False, "bounding_box": None},
        {"text": "Passport No: P123", "confidence": None, "low_confidence": False, "bounding_box": None},
    ]
    assert received == [(png_bytes(), "image/png")]


def test_requires_explicit_consent(monkeypatch):
    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/ocr/extract", files={"file": ("specimen.png", png_bytes(), "image/png")})

    response = asyncio.run(workflow())
    assert response.status_code == 400
    assert "Consent is required" in response.json()["detail"]


def test_playground_rejects_unsupported_or_invalid_image():
    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(
                "/ocr/extract",
                files={"file": ("sample.pdf", b"not an image", "application/pdf")},
                data={"consent": "true"},
            )

    response = asyncio.run(workflow())
    assert response.status_code == 400


def test_maps_missing_qwen_configuration_to_503(monkeypatch):
    async def unavailable(data, mime):
        from app.services.qwen_vision import QwenVisionError

        raise QwenVisionError("Cannot connect to LM Studio. Start the Local Server in the LM Studio app, then retry.")

    monkeypatch.setattr("app.api.ocr.transcribe_document_image", unavailable)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(
                "/ocr/extract",
                files={"file": ("specimen.png", png_bytes(), "image/png")},
                data={"consent": "true"},
            )

    response = asyncio.run(workflow())
    assert response.status_code == 503


def test_qwen_playground_config_does_not_expose_secret(monkeypatch):
    monkeypatch.setattr("app.api.ocr.is_qwen_configured", lambda: True)
    monkeypatch.setattr("app.api.ocr.qwen_model_name", lambda: "qwen/test-vision")

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/ocr/config")

    response = asyncio.run(workflow())
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["model"] == "qwen/test-vision"
    assert payload["provider"] == "LM Studio (local)"
    assert "local LM Studio server" in payload["disclosure"]
    assert "key" not in payload
