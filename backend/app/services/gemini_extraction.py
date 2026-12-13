"""Gemini vision extraction for user-reviewed citizenship document candidates."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from dotenv import load_dotenv

from app.schemas.citizenship import (
    CitizenshipExtraction,
    CitizenshipFields,
    ExtractedField,
    FieldProvenance,
    FieldStatus,
    OCRLine,
)
from app.services.normalization import normalize_candidate

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_REPOSITORY_ROOT / ".env")

DEFAULT_MODEL = "gemini-3.6-flash"
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiExtractionError(RuntimeError):
    """Safe-to-display Gemini configuration or processing failure."""


def _response_schema() -> dict[str, Any]:
    candidate = {
        "type": "OBJECT",
        "properties": {
            "original_text": {
                "type": "STRING",
                "description": "Exact visible value text only, without its field label.",
            },
            "status": {
                "type": "STRING",
                "enum": ["found", "missing", "unreadable", "not_applicable"],
            },
            "alternatives": {"type": "ARRAY", "items": {"type": "STRING"}},
        },
        "required": ["original_text", "status", "alternatives"],
    }
    field_properties = {
        key: candidate for key in CitizenshipFields.model_fields
    }
    return {
        "type": "OBJECT",
        "properties": {
            "observed_text_lines": {"type": "ARRAY", "items": {"type": "STRING"}},
            "document_type": {
                "type": "STRING",
                "enum": ["citizenship", "national_identity_card", "other"],
            },
            "fields": {
                "type": "OBJECT",
                "properties": field_properties,
                "required": list(field_properties),
            },
        },
        "required": ["observed_text_lines", "document_type", "fields"],
    }


def _prompt() -> str:
    fields = ", ".join(CitizenshipFields.model_fields)
    return f"""Read this image of a Nepali citizenship certificate or National Identity Card. Return only evidence visible in the image.
Set document_type to 'citizenship' for a citizenship certificate, 'national_identity_card' for a National Identity Card, or 'other' if neither is supported by visible evidence.
Transcribe Nepali text in Devanagari and English text as printed. For each field, original_text is
the exact visible value only, excluding its label. Do not translate, transliterate,
guess, repair, or infer missing values. Preserve dates as printed and keep BS and AD fields separate.
For each canonical field below, set original_text to the exact visible value, or an empty string
when absent. Use status 'unreadable' only when the field is visibly present but cannot be read;
'not_applicable' only when the document explicitly says so; otherwise absent fields are 'missing'.
Keep alternatives only for genuinely ambiguous visible readings. observed_text_lines should contain
the visible text lines in reading order. All output remains an unverified suggestion for a person to
review. Use national_id_number only for a National Identity Card number and citizenship_number only for a citizenship certificate number. Canonical fields: {fields}."""


def _candidate_field(
    value: Any, document_id: Any, line_indices: dict[str, list[int]]
) -> ExtractedField:
    item = value if isinstance(value, dict) else {}
    original = item.get("original_text")
    original = original.strip() if isinstance(original, str) else None
    try:
        status = FieldStatus(item.get("status", "missing"))
    except ValueError:
        status = FieldStatus.UNREADABLE if original else FieldStatus.MISSING

    if original:
        status = FieldStatus.FOUND
        normalized = normalize_candidate(original)
    else:
        normalized = None
        if status == FieldStatus.FOUND:
            status = FieldStatus.UNREADABLE

    alternatives = item.get("alternatives", [])
    if not isinstance(alternatives, list):
        alternatives = []
    safe_alternatives = [
        normalize_candidate(entry) for entry in alternatives
        if isinstance(entry, str) and entry.strip()
    ][:3]
    matching_indices = []
    if original:
        normalized_original = normalize_candidate(original)
        matching_indices = [
            index for line, indices in line_indices.items() if normalized_original in line
            for index in indices
        ]

    return ExtractedField(
        status=status,
        original_text=original,
        normalized_value=normalized,
        confidence=None,
        alternatives=safe_alternatives,
        source=FieldProvenance(
            document_id=document_id,
            line_indices=matching_indices,
            method="gemini",
        ),
    )


async def extract_with_gemini(image_bytes: bytes, mime_type: str) -> CitizenshipExtraction:
    """Send an in-memory image to Gemini and return canonical, unverified fields."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiExtractionError("Gemini is not configured. Set GEMINI_API_KEY in the project .env file.")

    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    endpoint = GEMINI_API_URL.format(model=model)
    request_body = {
        "contents": [{
            "parts": [
                {"text": _prompt()},
                {"inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }},
            ],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": _response_schema(),
            "temperature": 0,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                endpoint,
                headers={"x-goog-api-key": api_key},
                json=request_body,
            )
    except httpx.TimeoutException as exc:
        raise GeminiExtractionError("Gemini extraction timed out. Try again with a smaller or clearer image.") from exc
    except httpx.HTTPError as exc:
        raise GeminiExtractionError("Could not connect to Gemini. Check the backend's internet connection.") from exc

    if response.status_code in {401, 403}:
        raise GeminiExtractionError("Gemini rejected the API key. Check GEMINI_API_KEY in the project .env file.")
    if response.status_code == 429:
        raise GeminiExtractionError("Gemini rate limit or quota reached. Check your Google AI Studio quota.")
    if response.status_code >= 500:
        raise GeminiExtractionError("Gemini is temporarily unavailable. Try again shortly.")
    if response.status_code >= 400:
        raise GeminiExtractionError("Gemini could not process this image. Check the file and configured model.")

    try:
        body = response.json()
        text_parts = [
            part["text"]
            for candidate in body.get("candidates", [])
            for part in candidate.get("content", {}).get("parts", [])
            if isinstance(part.get("text"), str)
        ]
        payload = json.loads("\n".join(text_parts))
    except (ValueError, TypeError, KeyError) as exc:
        raise GeminiExtractionError("Gemini returned an unreadable extraction result. Please try again.") from exc

    document_id = uuid4()
    observed = payload.get("observed_text_lines", [])
    if not isinstance(observed, list):
        observed = []
    raw_lines = [OCRLine(text=line.strip()) for line in observed if isinstance(line, str) and line.strip()][:300]
    line_indices: dict[str, list[int]] = {}
    for index, line in enumerate(raw_lines):
        line_indices.setdefault(normalize_candidate(line.text), []).append(index)

    returned_fields = payload.get("fields", {})
    if not isinstance(returned_fields, dict):
        raise GeminiExtractionError("Gemini returned an invalid field structure. Please try again.")
    fields = CitizenshipFields()
    for key in CitizenshipFields.model_fields:
        setattr(fields, key, _candidate_field(returned_fields.get(key), document_id, line_indices))

    return CitizenshipExtraction(
        document_id=document_id,
        document_type=payload.get("document_type", "other"),
        raw_ocr_text=raw_lines,
        fields=fields,
    )
