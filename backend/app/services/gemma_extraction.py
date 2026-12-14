"""OCR-grounded structured extraction through Google's hosted Gemma API."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError

from app.schemas.citizenship import (
    CitizenshipExtraction,
    CitizenshipFields,
    CommonPersonalFields,
    ExtractedDateField,
    FieldStatus,
    OCRLine,
)
from app.services.gemini_extraction import (
    DOCUMENT_INSTRUCTIONS,
    DOCUMENT_MODELS,
    _candidate_field,
    _response_schema,
    classify_document_from_text,
)
from app.services.normalization import normalize_candidate

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_REPOSITORY_ROOT / ".env")

DEFAULT_GEMMA_MODEL = "gemma-3-27b-it"
DEFAULT_GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
GEMMA_TIMEOUT_SECONDS = 90


class GemmaExtractionError(RuntimeError):
    """Safe-to-display error from Gemma configuration or extraction."""


def _ocr_context(lines: list[OCRLine]) -> str:
    """Serialize OCR metadata as bounded context without altering raw records."""
    return json.dumps(
        [
            {
                "line_index": index,
                "text": line.text,
                "ocr_confidence": line.confidence,
                "low_confidence": line.low_confidence,
                "bounding_box": line.bounding_box,
            }
            for index, line in enumerate(lines)
        ],
        ensure_ascii=False,
    )[:50000]


def _classification_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "document_type": {"type": "STRING", "enum": [*DOCUMENT_MODELS, "other"]},
        },
        "required": ["document_type"],
    }


async def extract_with_gemma(lines: list[OCRLine]) -> CitizenshipExtraction:
    """Classify and extract from OCR text; image bytes are never sent to Gemma."""
    api_key = os.environ.get("GEMMA_API_KEY", "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GemmaExtractionError("Gemma is not configured. Set GEMMA_API_KEY or GEMINI_API_KEY in the backend .env file.")
    if not lines:
        raise GemmaExtractionError("OCR returned no text to extract. Try a clearer document image.")

    model = os.environ.get("GEMMA_MODEL", DEFAULT_GEMMA_MODEL).strip() or DEFAULT_GEMMA_MODEL
    base_url = os.environ.get("GEMINI_API_BASE_URL", DEFAULT_GEMINI_API_BASE_URL).rstrip("/")
    context = _ocr_context(lines)

    async def generate(prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        request_body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema,
                "temperature": 0,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(GEMMA_TIMEOUT_SECONDS, connect=10)) as client:
                response = await client.post(
                    f"{base_url}/models/{model}:generateContent",
                    headers={"x-goog-api-key": api_key},
                    json=request_body,
                )
        except httpx.TimeoutException as exc:
            raise GemmaExtractionError("Gemma extraction timed out. Retry with a smaller or clearer image.") from exc
        except httpx.HTTPError as exc:
            raise GemmaExtractionError("Could not connect to the Google Gemini API for Gemma.") from exc

        if response.status_code in {401, 403}:
            raise GemmaExtractionError("Google rejected the Gemma API key. Check GEMMA_API_KEY or GEMINI_API_KEY.")
        if response.status_code == 429:
            raise GemmaExtractionError("Gemma rate limit or quota reached. Try again later.")
        if response.status_code >= 500:
            raise GemmaExtractionError("The Google Gemini API is temporarily unavailable.")
        if response.status_code >= 400:
            try:
                detail = response.json().get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                detail = ""
            detail = " ".join(str(detail).split())[:300]
            raise GemmaExtractionError(
                f"Gemma request failed (HTTP {response.status_code}): {detail or 'Check model access and structured output support.'}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise GemmaExtractionError("Gemma returned an invalid API response.") from exc

    document_type = classify_document_from_text("\n".join(line.text for line in lines))
    if document_type is None:
        classification = await generate(
            "Classify this OCR text from a Nepalese identity document. Do not infer from image layout. "
            "Return citizenship, passport, driving_license, national_identity_card, or other. "
            "If labels do not support a listed type, return other. OCR text and confidence metadata: " + context,
            _classification_schema(),
        )
        try:
            document_type = _response_text(classification).get("document_type")
        except (GemmaExtractionError, ValueError, TypeError, KeyError) as exc:
            raise GemmaExtractionError("Gemma could not classify the document from its OCR text.") from exc

    if document_type not in DOCUMENT_MODELS:
        raise GemmaExtractionError("OCR text does not identify a supported citizenship certificate, passport, driving license, or National Identity Card.")

    fields = list(DOCUMENT_MODELS[document_type].model_fields)
    if document_type == "citizenship":
        fields = list(dict.fromkeys([*fields, *CitizenshipFields.model_fields]))
    extraction_prompt = f"""Extract fields from OCR text for a Nepalese {document_type}. {DOCUMENT_INSTRUCTIONS[document_type]}
Return only facts explicitly supported by the OCR text. Never infer, translate or repair uncertain text. Keep Nepali and English source spellings. Every field must be present in the response schema. Use empty original_text and status missing when absent; use unreadable for a visibly present but illegible candidate. Preserve the exact source value in original_text. Distinguish OCR confidence from your extraction confidence: confidence is your confidence that this OCR span maps to this field, and OCR confidence is supplied separately in the input. Mark uncertain values unreadable, return alternatives when readings conflict, and include source_line_indices for each selected span. For date values retain calendar and normalized_date only when confidently interpretable; never convert BS to AD.
Document type: {document_type}
Expected document-specific fields: {json.dumps(fields, ensure_ascii=False)}
OCR lines and metadata: {context}"""

    payload = await generate(extraction_prompt, _response_schema(document_type))
    result = _response_text(payload)
    response_type = result.get("document_type")
    if response_type != document_type:
        raise GemmaExtractionError("Gemma returned a document type that conflicts with the classified OCR text.")
    try:
        return _build_extraction(result, document_type, lines)
    except (ValidationError, TypeError, ValueError) as exc:
        raise GemmaExtractionError("Gemma returned fields that do not match the extraction schema.") from exc


def _response_text(response: dict[str, Any]) -> dict[str, Any]:
    try:
        text_parts = [
            part["text"]
            for candidate in response.get("candidates", [])
            for part in candidate.get("content", {}).get("parts", [])
            if isinstance(part.get("text"), str)
        ]
        parsed = json.loads("\n".join(text_parts))
    except (ValueError, TypeError, KeyError) as exc:
        raise GemmaExtractionError("Gemma returned malformed structured JSON.") from exc
    if not isinstance(parsed, dict):
        raise GemmaExtractionError("Gemma response must be a JSON object.")
    return parsed


def _build_extraction(payload: dict[str, Any], document_type: str, lines: list[OCRLine]) -> CitizenshipExtraction:
    """Validate model output and attach provenance/review flags to OCR lines."""
    document_id = uuid4()
    line_indices: dict[str, list[int]] = {}
    for index, line in enumerate(lines):
        line_indices.setdefault(normalize_candidate(line.text), []).append(index)

    raw_fields = payload.get("fields")
    raw_common = payload.get("common_fields")
    if not isinstance(raw_fields, dict) or not isinstance(raw_common, dict):
        raise GemmaExtractionError("Gemma response is missing common_fields or document fields.")

    def make_field(raw: Any, is_date: bool = False):
        item = raw if isinstance(raw, dict) else {}
        candidate = _candidate_field(item, document_id, line_indices, method="gemma")
        if is_date:
            candidate = ExtractedDateField(
                **candidate.model_dump(),
                calendar=item.get("calendar"),
                normalized_date=item.get("normalized_date"),
            )
        return candidate

    common_values: dict[str, Any] = {}
    for key, model_field in CommonPersonalFields.model_fields.items():
        common_values[key] = make_field(raw_common.get(key), model_field.annotation is ExtractedDateField)
    model = DOCUMENT_MODELS[document_type]
    doc_values: dict[str, Any] = {}
    for key, model_field in model.model_fields.items():
        doc_values[key] = make_field(raw_fields.get(key), model_field.annotation is ExtractedDateField)

    legacy = CitizenshipFields()
    if document_type == "citizenship":
        for key in CitizenshipFields.model_fields:
            legacy_value = doc_values.get(key) or _candidate_field(raw_fields.get(key), document_id, line_indices, method="gemma")
            setattr(legacy, key, legacy_value)
        if common_values["document_number"].normalized_value is None:
            common_values["document_number"] = legacy.citizenship_number

    confidence_map: dict[str, float | None] = {}
    review_reasons: set[str] = set()
    for group, values in (("common_fields", common_values), ("document_fields", doc_values)):
        for key, field in values.items():
            full_key = f"{group}.{key}"
            confidence_map[full_key] = field.confidence
            source_indices = field.source.line_indices if field.source else []
            if any(lines[index].low_confidence for index in source_indices if 0 <= index < len(lines)):
                review_reasons.add(f"{full_key} uses low-confidence OCR text")
            if field.status == FieldStatus.UNREADABLE:
                review_reasons.add(f"{full_key} needs manual reading")
            if "date_of_birth" in key and (field.alternatives or field.status == FieldStatus.UNREADABLE):
                review_reasons.add(f"{full_key} has an ambiguous date of birth")

    common_model = CommonPersonalFields(**common_values)
    extraction_data = {
        "common_fields": common_model.model_dump(mode="json"),
        "document_fields": {key: value.model_dump(mode="json") for key, value in doc_values.items()},
    }
    warnings = payload.get("warnings", [])
    warnings = [" ".join(item.split())[:300] for item in warnings if isinstance(item, str)][:20] if isinstance(warnings, list) else []
    return CitizenshipExtraction(
        document_id=document_id,
        document_type=document_type,
        raw_ocr_text=lines,
        fields=legacy,
        common_fields=common_model,
        document_fields=doc_values,
        warnings=warnings,
        extracted_data=extraction_data,
        field_confidence=confidence_map,
        review_required=bool(review_reasons),
        review_reasons=sorted(review_reasons),
    )
