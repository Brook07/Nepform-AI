"""Gemma API tests use mocked HTTP responses; no key or network is required."""

import asyncio
import json
from tempfile import SpooledTemporaryFile

import httpx
import pytest

from app.schemas.citizenship import (
    CitizenshipDocumentFields,
    CommonPersonalFields,
    OCRLine,
)
from app.services import gemma_extraction as service


def candidate(value="", *, status=None, confidence=None, source_line_indices=None, alternatives=None):
    result = {
        "original_text": value,
        "status": status or ("found" if value else "missing"),
        "alternatives": alternatives or [],
        "confidence": confidence,
        "source_line_indices": source_line_indices or [],
    }
    return result


def extraction_payload(document_type="citizenship"):
    model = service.DOCUMENT_MODELS[document_type]
    common = {key: candidate() for key in CommonPersonalFields.model_fields}
    fields = {key: candidate() for key in model.model_fields}
    if document_type == "citizenship":
        fields.update({key: candidate() for key in service.CitizenshipFields.model_fields})
    return {
        "document_type": document_type,
        "observed_text_lines": ["legacy ignored; OCR input is preserved"],
        "common_fields": common,
        "fields": fields,
        "warnings": [],
    }


def gemma_response(payload):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}}]}


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload or {}

    def json(self):
        return self.payload


class FakeClient:
    responses = []
    requests = []

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, *, headers, json):
        type(self).requests.append((url, headers, json))
        response = type(self).responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def setup_provider(monkeypatch, responses):
    FakeClient.responses = list(responses)
    FakeClient.requests = []
    monkeypatch.setattr(service.httpx, "AsyncClient", FakeClient)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-only")
    monkeypatch.setenv("GEMMA_MODEL", "gemma-test-model")
    monkeypatch.setenv("GEMINI_API_BASE_URL", "https://example.test/v1beta")


def test_successful_citizenship_extraction_preserves_ocr_and_adds_structured_fields(monkeypatch):
    lines = [
        OCRLine(text="नागरिकता प्रमाणपत्र", confidence=0.97, bounding_box=[(1, 2), (3, 2), (3, 4)]),
        OCRLine(text="नाम: जीवन बराल", confidence=0.34, low_confidence=True),
        OCRLine(text="नागरिकता नम्बर: १२३४", confidence=0.95),
    ]
    payload = extraction_payload()
    payload["common_fields"]["full_name"] = candidate("जीवन बराल", confidence=0.91, source_line_indices=[1])
    payload["fields"]["full_name_ne"] = candidate("जीवन बराल", confidence=0.9, source_line_indices=[1])
    payload["fields"]["citizenship_number"] = candidate("१२३४", confidence=0.99, source_line_indices=[2])
    setup_provider(monkeypatch, [FakeResponse(payload=gemma_response(payload))])

    result = asyncio.run(service.extract_with_gemma(lines))

    assert result.document_type == "citizenship"
    assert [line.model_dump() for line in result.raw_ocr_text] == [line.model_dump() for line in lines]
    assert result.common_fields.full_name.normalized_value == "जीवन बराल"
    assert result.fields.citizenship_number.original_text == "१२३४"
    assert result.fields.citizenship_number.normalized_value == "1234"
    assert result.field_confidence["common_fields.full_name"] == 0.91
    assert result.review_required is True
    assert "common_fields.full_name uses low-confidence OCR text" in result.review_reasons
    assert result.extracted_data["common_fields"]["document_number"]["original_text"] == "१२३४"
    sent = FakeClient.requests[0][2]["contents"][0]["parts"][0]["text"]
    assert "नाम: जीवन बराल" in sent and "bounding_box" in sent


@pytest.mark.parametrize("document_type", ["citizenship", "passport", "driving_license", "national_identity_card"])
def test_every_document_type_schema_defaults_missing_fields_to_null(document_type):
    payload = extraction_payload(document_type)
    lines = [OCRLine(text="supported document label")]
    result = service._build_extraction(payload, document_type, lines)
    assert result.document_type == document_type
    assert result.common_fields.full_name.normalized_value is None
    assert all(field.normalized_value is None for field in result.document_fields.values())
    assert set(result.document_fields) == set(service.DOCUMENT_MODELS[document_type].model_fields)


def test_nepali_and_english_values_are_preserved_without_translation(monkeypatch):
    lines = [OCRLine(text="Passport Passport No: P123 नाम: नमुना व्यक्ति")]
    payload = extraction_payload("passport")
    payload["common_fields"]["full_name"] = candidate("नमुना व्यक्ति", confidence=0.88)
    payload["fields"]["passport_number"] = candidate("P123", confidence=0.98)
    setup_provider(monkeypatch, [FakeResponse(payload=gemma_response(payload))])
    result = asyncio.run(service.extract_with_gemma(lines))
    assert result.common_fields.full_name.original_text == "नमुना व्यक्ति"
    assert result.document_fields["passport_number"].original_text == "P123"


def test_ambiguous_dob_is_retained_and_requires_review(monkeypatch):
    lines = [OCRLine(text="Citizenship certificate citizenship no Date of Birth 01/02/03")]
    payload = extraction_payload()
    payload["common_fields"]["date_of_birth"] = candidate(
        "01/02/03", status="unreadable", alternatives=["2003-02-01", "2003-01-02"], confidence=0.35,
    )
    setup_provider(monkeypatch, [FakeResponse(payload=gemma_response(payload))])
    result = asyncio.run(service.extract_with_gemma(lines))
    field = result.common_fields.date_of_birth
    assert field.status == "unreadable"
    assert field.original_text == "01/02/03"
    assert field.normalized_value is None
    assert result.review_required


def test_invalid_model_json_is_rejected(monkeypatch):
    setup_provider(monkeypatch, [FakeResponse(payload={"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})])
    with pytest.raises(service.GemmaExtractionError, match="malformed structured JSON"):
        asyncio.run(service.extract_with_gemma([OCRLine(text="Citizenship certificate Citizenship No")]))


def test_unsupported_document_type_is_rejected_after_classification(monkeypatch):
    setup_provider(monkeypatch, [FakeResponse(payload=gemma_response({"document_type": "other"}))])
    with pytest.raises(service.GemmaExtractionError, match="does not identify a supported"):
        asyncio.run(service.extract_with_gemma([OCRLine(text="Electricity bill customer number" )]))


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (FakeResponse(status_code=401, payload={"error": {"message": "bad key"}}), "rejected"),
        (FakeResponse(status_code=429, payload={}), "rate limit or quota"),
        (httpx.ReadTimeout("slow"), "timed out"),
    ],
)
def test_gemma_api_errors_and_timeouts_are_reported_without_credentials(monkeypatch, response, message):
    setup_provider(monkeypatch, [response])
    lines = [OCRLine(text="Passport Passport No: P123")]
    with pytest.raises(service.GemmaExtractionError, match=message):
        asyncio.run(service.extract_with_gemma(lines))


def test_missing_api_key_is_a_configuration_error(monkeypatch):
    monkeypatch.delenv("GEMMA_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(service.GemmaExtractionError, match="not configured"):
        asyncio.run(service.extract_with_gemma([OCRLine(text="Passport Passport No P1")]))


def test_existing_extract_route_keeps_legacy_fields_and_adds_gemma_metadata(monkeypatch):
    import app.api.documents as documents_api
    from starlette.datastructures import Headers, UploadFile

    monkeypatch.setenv("EXTRACTION_PROVIDER", "gemma")
    monkeypatch.setattr(documents_api, "decode_image", lambda image, mime: object())
    monkeypatch.setattr(documents_api, "preprocess_for_ocr", lambda image, mime: object())
    raw_lines = [OCRLine(text="Citizenship Certificate Citizenship No: 123", confidence=0.9)]
    monkeypatch.setattr(documents_api, "extract_ocr_lines", lambda image: raw_lines)
    expected = service._build_extraction(extraction_payload("citizenship"), "citizenship", raw_lines)

    async def fake_gemma(lines):
        assert lines == raw_lines
        return expected

    monkeypatch.setattr(documents_api, "extract_with_gemma", fake_gemma)

    async def request():
        file_obj = SpooledTemporaryFile()
        file_obj.write(b"synthetic-image")
        file_obj.seek(0)
        upload = UploadFile(file=file_obj, filename="synthetic.png", headers=Headers({"content-type": "image/png"}))
        return await documents_api.extract_document_with_gemini(upload)

    result = asyncio.run(request())
    response = result.model_dump(mode="json")
    assert "fields" in response and "raw_ocr_text" in response
    assert "common_fields" in response and "document_fields" in response
    assert "extracted_data" in response and "field_confidence" in response
    assert "review_required" in response and "review_reasons" in response
    assert response["raw_ocr_text"][0]["text"] == raw_lines[0].text
