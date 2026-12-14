"""API and image-processing tests using a synthetic citizenship specimen."""

import asyncio
from tempfile import SpooledTemporaryFile

import cv2
import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from starlette.datastructures import Headers, UploadFile

from app.api.documents import upload_citizenship_document
from app.main import app
from app.core.database import SQLiteStore
from app.schemas.citizenship import OCRLine
from app.services.image_processing import ImageValidationError, decode_and_preprocess
from app.services import ocr as ocr_service


def synthetic_specimen() -> bytes:
    """Create a synthetic, non-personal specimen image for the upload tests."""
    image = np.full((360, 900, 3), 255, dtype=np.uint8)
    cv2.putText(image, "SPECIMEN CITIZENSHIP CERTIFICATE", (35, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2, cv2.LINE_AA)
    cv2.putText(image, "Name: Ram Bahadur Sharma", (35, 145),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 0, 0), 2, cv2.LINE_AA)
    cv2.putText(image, "District: Kathmandu", (35, 220),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 0, 0), 2, cv2.LINE_AA)
    success, encoded = cv2.imencode(".png", image)
    assert success
    return encoded.tobytes()


def test_health_returns_running_status() -> None:
    async def request_health() -> tuple[int, dict[str, str]]:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/health")
            return response.status_code, response.json()

    status_code, response_body = asyncio.run(request_health())
    assert status_code == 200
    assert response_body == {"status": "ok", "service": "NepForm AI backend"}


def test_root_redirects_to_ocr_playground() -> None:
    async def request_root():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/", follow_redirects=False)

    response = asyncio.run(request_root())
    assert response.status_code == 307
    assert response.headers["location"] == "/ocr-playground/"


def test_upload_preprocesses_synthetic_specimen_and_returns_ocr_lines(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    import app.api.documents as documents_api

    seen_shapes: list[tuple[int, ...]] = []

    def fake_extract_ocr_lines(image: np.ndarray) -> list[OCRLine]:
        seen_shapes.append(image.shape)
        return [
            OCRLine(text="SPECIMEN CITIZENSHIP CERTIFICATE", confidence=0.99),
            OCRLine(text="Name: Sample Person", confidence=0.91),
            OCRLine(text="District: Test District", confidence=0.86),
        ]

    monkeypatch.setattr(documents_api, "extract_ocr_lines", fake_extract_ocr_lines)
    store = SQLiteStore(tmp_path / "documents.sqlite3")

    async def upload_specimen():
        temporary_file = SpooledTemporaryFile(max_size=1024 * 1024)
        temporary_file.write(synthetic_specimen())
        temporary_file.seek(0)
        upload = UploadFile(
            file=temporary_file,
            filename="synthetic-citizenship.png",
            headers=Headers({"content-type": "image/png"}),
        )
        return await upload_citizenship_document(upload, store)

    extraction = asyncio.run(upload_specimen())
    assert extraction.document_type == "citizenship"
    assert extraction.raw_ocr_text[0].text == "SPECIMEN CITIZENSHIP CERTIFICATE"
    assert extraction.fields.full_name_en.normalized_value == "Sample Person"
    assert extraction.fields.district.original_text == "District: Test District"
    assert len(seen_shapes) == 1
    assert seen_shapes[0][2] == 3


def test_upload_returns_400_for_non_image_payload() -> None:
    from fastapi import HTTPException

    async def upload_invalid_file() -> None:
        temporary_file = SpooledTemporaryFile(max_size=1024 * 1024)
        temporary_file.write(b"not a png")
        temporary_file.seek(0)
        upload = UploadFile(
            file=temporary_file,
            filename="not-a-png.png",
            headers=Headers({"content-type": "image/png"}),
        )
        await upload_citizenship_document(upload, SQLiteStore(":memory:"))

    with pytest.raises(HTTPException) as error:
        asyncio.run(upload_invalid_file())
    assert error.value.status_code == 400


@pytest.mark.parametrize("content_type", ["application/pdf", "image/webp", None])
def test_rejects_unsupported_content_type(content_type: str | None) -> None:
    with pytest.raises(ImageValidationError, match="Only JPEG and PNG"):
        decode_and_preprocess(synthetic_specimen(), content_type)


def test_rejects_invalid_image_bytes() -> None:
    with pytest.raises(ImageValidationError, match="not a valid"):
        decode_and_preprocess(b"\x89PNG\r\n\x1a\ncorrupt", "image/png")


def test_rejects_mismatched_image_type() -> None:
    with pytest.raises(ImageValidationError, match="does not match PNG"):
        decode_and_preprocess(b"not a png", "image/png")


def test_rejects_oversized_upload() -> None:
    with pytest.raises(ImageValidationError, match="10 MB"):
        decode_and_preprocess(b"0" * (10 * 1024 * 1024 + 1), "image/png")


def test_tesseract_result_is_returned_as_clean_text_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ocr_service, "extract_ocr_lines", lambda image: [
        OCRLine(text="नाम: परीक्षण"), OCRLine(text="District: Kathmandu")
    ])
    lines = ocr_service.extract_text(np.zeros((16, 16, 3), dtype=np.uint8))

    assert lines == ["नाम: परीक्षण", "District: Kathmandu"]


def test_ocr_line_confidence_is_preserved_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ocr_service, "extract_ocr_lines", lambda image: [
        OCRLine(text="Name: Sample", confidence=0.92),
        OCRLine(text="District: Test", confidence=0.71),
    ])
    lines = ocr_service.extract_ocr_lines(np.zeros((16, 16, 3), dtype=np.uint8))

    assert [line.text for line in lines] == ["Name: Sample", "District: Test"]
    assert [line.confidence for line in lines] == [0.92, 0.71]
