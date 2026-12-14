"""Gemini vision extraction for user-reviewed citizenship document candidates."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import cv2
from dotenv import load_dotenv

from app.schemas.citizenship import (
    CitizenshipExtraction,
    CitizenshipFields,
    CommonPersonalFields,
    CitizenshipDocumentFields,
    PassportDocumentFields,
    DrivingLicenseDocumentFields,
    NationalIdDocumentFields,
    ExtractedField,
    ExtractedDateField,
    FieldProvenance,
    FieldStatus,
    OCRLine,
)
from app.services.normalization import normalize_candidate
from app.services.ocr import OCRDependencyError, extract_ocr_lines

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_REPOSITORY_ROOT / ".env")

DEFAULT_MODEL = "gemini-3.6-flash"
GEMINI_REQUEST_TIMEOUT_SECONDS = 75
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

DOCUMENT_MODELS = {
    "citizenship": CitizenshipDocumentFields,
    "passport": PassportDocumentFields,
    "driving_license": DrivingLicenseDocumentFields,
    "national_identity_card": NationalIdDocumentFields,
}
DOCUMENT_INSTRUCTIONS = {
    "citizenship": "Nepali citizenship certificate; inspect family, address, citizenship type, authority and issue date fields.",
    "passport": "Passport; carefully transcribe passport number, personal details, dates and the complete MRZ when visible.",
    "driving_license": "Nepal driving license; inspect license number, categories, issue/expiry dates, blood group and issuing office.",
    "national_identity_card": "Nepal National Identity Card, whether a physical smart card, A4 printed copy, A4 scan, table-formatted sheet, photocopy, or photograph of a printed document. An A4 page is a valid NID format. Recognize English/Nepali labels including National Identity Card, National Identity Number/NIN, राष्ट्रिय परिचयपत्र, राष्ट्रिय परिचयपत्र नम्बर, नाम, जन्म मिति, नागरिकता नम्बर, and स्थायी/अस्थायी ठेगाना. Extract only visible values; some fields may not appear on every printout.",
}

DOCUMENT_TEXT_CUES = {
    "national_identity_card": (
        "national identity card", "national identity number", "national id", "nin",
        "राष्ट्रिय परिचयपत्र", "राष्ट्रिय परिचयपत्र नम्बर", "परिचयपत्र नम्बर",
        "नाम", "जन्म मिति", "नागरिकता नम्बर", "स्थायी ठेगाना", "temporary address",
    ),
    "citizenship": ("citizenship certificate", "citizenship no", "नागरिकता प्रमाणपत्र", "नागरिकता नम्बर"),
    "passport": ("passport", "passport no", "पासपोर्ट", "travel document"),
    "driving_license": ("driving licence", "driving license", "license no", "licence no", "चालक अनुमतिपत्र", "सवारी चालक"),
}


def _gemini_api_key() -> str:
    """Use the requested key first, with existing keys as fallbacks."""
    return (
        os.environ.get("GEMINI_API_KEY_1", "").strip()
        or os.environ.get("GEMINI_API_KEY_2", "").strip()
        or os.environ.get("GEMINI_API_KEY", "").strip()
    )


def _configured_extraction_provider() -> str:
    """Default to Gemini; DeepSeek must be selected explicitly."""
    return os.environ.get("EXTRACTION_PROVIDER", "").strip().lower() or "gemini"


def classify_document_from_text(text: str) -> str | None:
    """Classify from multiple identifying OCR terms, never image dimensions."""
    folded = " ".join(text.casefold().split())
    # Generic personal-data labels such as name, DOB, and citizenship number
    # also appear on NID printouts; they must not outweigh a certificate cue.
    nid_identifiers = DOCUMENT_TEXT_CUES["national_identity_card"][:7]
    if any(cue.casefold() in folded for cue in nid_identifiers):
        return "national_identity_card"

    specific_cues = {
        kind: cues for kind, cues in DOCUMENT_TEXT_CUES.items()
        if kind != "national_identity_card"
    }
    scores = {kind: sum(cue.casefold() in folded for cue in cues) for kind, cues in specific_cues.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= 2 else None


class GeminiExtractionError(RuntimeError):
    """Safe-to-display Gemini configuration or processing failure."""


def _response_schema(document_type: str | None = None) -> dict[str, Any]:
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
            "calendar": {"type": "STRING", "enum": ["BS", "AD", "unknown"]},
            "normalized_date": {"type": "STRING"},
            "confidence": {"type": "NUMBER"},
            "source_line_indices": {"type": "ARRAY", "items": {"type": "INTEGER"}},
        },
        "required": ["original_text", "status", "alternatives"],
    }
    if document_type is None:
        return {
            "type": "OBJECT",
            "properties": {"document_type": {"type": "STRING", "enum": [*DOCUMENT_MODELS, "other"]}},
            "required": ["document_type"],
        }
    selected_model = DOCUMENT_MODELS.get(document_type)
    field_models = [selected_model] if selected_model else []
    field_properties = {key: candidate for model in field_models for key in model.model_fields}
    if document_type == "citizenship":
        field_properties.update({key: candidate for key in CitizenshipFields.model_fields})
    return {
        "type": "OBJECT",
        "properties": {
            "observed_text_lines": {"type": "ARRAY", "items": {"type": "STRING"}},
            "document_type": {
                "type": "STRING",
                "enum": [document_type],
            },
            "common_fields": {"type": "OBJECT", "properties": {key: candidate for key in CommonPersonalFields.model_fields}, "required": list(CommonPersonalFields.model_fields)},
            "fields": {
                "type": "OBJECT",
                "properties": field_properties,
                "required": list(field_properties),
            },
        },
        "required": ["observed_text_lines", "document_type", "common_fields", "fields"],
    }


def _prompt(document_type: str | None = None) -> str:
    if document_type is None:
        return "Inspect all visible text and document structure and identify the document type using content, not page size, aspect ratio, card proportions, or layout. A Nepal National Identity Card may be a physical smart card OR an A4 printed/scanned/photographed copy with tables. Recognize both English and Nepali labels such as National Identity Number/NIN, National Identity Card, राष्ट्रिय परिचयपत्र, राष्ट्रिय परिचयपत्र नम्बर, नागरिकता नम्बर, जन्म मिति, and स्थायी ठेगाना. Consider front/back images and photocopies valid. Return other only when the text and structure do not support one of the four Nepal document types."
    fields = list(DOCUMENT_MODELS[document_type].model_fields)
    if document_type == "citizenship":
        fields = list(dict.fromkeys([*fields, *CitizenshipFields.model_fields]))
    return f"""Extract information from this Nepalese {document_type} image. {DOCUMENT_INSTRUCTIONS[document_type]}
Transcribe Nepali text in Devanagari and English text as printed. For each field, original_text is
the exact visible value only, excluding its label. Do not translate, transliterate,
guess, repair, or infer missing values. Preserve dates as printed and keep BS and AD fields separate.
For date fields also return calendar (BS, AD, or unknown) and normalized_date only when confidently interpretable as YYYY-MM-DD. Never approximate a BS conversion. Distinguish birth dates from issue and expiry dates. If DOB is ambiguous, keep the source text, set status unreadable, and add a warning.
For each canonical field below, set original_text to the exact visible value, or an empty string
when absent. Use status 'unreadable' only when the field is visibly present but cannot be read;
'not_applicable' only when the document explicitly says so; otherwise absent fields are 'missing'.
Keep alternatives only for genuinely ambiguous visible readings. Include every field in common_fields and fields; use empty original_text and missing status when absent. Confidence must reflect visual evidence, not model certainty. observed_text_lines should contain visible text lines in reading order. All output is an unverified suggestion. Document-specific fields to populate: {json.dumps(fields)}."""


def _candidate_field(
    value: Any, document_id: Any, line_indices: dict[str, list[int]], method: str = "gemini"
) -> ExtractedField:
    item = value if isinstance(value, dict) else {}
    original = item.get("original_text")
    original = original.strip() if isinstance(original, str) else None
    try:
        status = FieldStatus(item.get("status", "missing"))
    except ValueError:
        status = FieldStatus.UNREADABLE if original else FieldStatus.MISSING

    if original and status != FieldStatus.UNREADABLE:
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
    supplied_indices = item.get("source_line_indices")
    if isinstance(supplied_indices, list):
        matching_indices = sorted({
            index for index in supplied_indices
            if isinstance(index, int) and 0 <= index < max((max(v) for v in line_indices.values() if v), default=-1) + 1
        })
    if original:
        normalized_original = normalize_candidate(original)
        if not matching_indices:
            matching_indices = [
                index for line, indices in line_indices.items() if normalized_original in line
                for index in indices
            ]

    return ExtractedField(
        status=status,
        original_text=original,
        normalized_value=normalized,
        confidence=(max(0.0, min(1.0, float(item["confidence"]))) if isinstance(item.get("confidence"), (int, float)) else None),
        alternatives=safe_alternatives,
        source=FieldProvenance(
            document_id=document_id,
            line_indices=matching_indices,
            method=method,
        ),
    )


async def extract_with_gemini(image_bytes: bytes, mime_type: str) -> CitizenshipExtraction:
    """Extract one of the supported Nepali documents into shared and legacy fields."""
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    configured_provider = _configured_extraction_provider()
    if configured_provider == "deepseek":
        if not deepseek_key:
            raise GeminiExtractionError("DeepSeek is selected but DEEPSEEK_API_KEY is not configured.")
        return await extract_with_deepseek(image_bytes, mime_type, deepseek_key)
    api_key = _gemini_api_key()
    if not api_key:
        raise GeminiExtractionError("Gemini is not configured. Set GEMINI_API_KEY_1 in the project .env file.")

    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    endpoint = GEMINI_API_URL.format(model=model)
    encoded_image = base64.b64encode(image_bytes).decode("ascii")

    async def generate(prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        request_body = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": encoded_image}},
                ],
            }],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema,
                "temperature": 0,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(GEMINI_REQUEST_TIMEOUT_SECONDS, connect=10)) as client:
                response = await client.post(endpoint, headers={"x-goog-api-key": api_key}, json=request_body)
        except httpx.TimeoutException as exc:
            raise GeminiExtractionError("Gemini extraction timed out. Try again with a smaller or clearer image.") from exc
        except httpx.HTTPError as exc:
            raise GeminiExtractionError("Could not connect to Gemini. Check the backend's internet connection.") from exc
        if response.status_code in {401, 403}:
            raise GeminiExtractionError("Gemini rejected the API key. Check GEMINI_API_KEY_1 in the project .env file.")
        if response.status_code == 429:
            raise GeminiExtractionError("Gemini rate limit or quota reached. Check your Google AI Studio quota.")
        if response.status_code >= 500:
            raise GeminiExtractionError("Gemini is temporarily unavailable. Try again shortly.")
        if response.status_code >= 400:
            try:
                detail = response.json().get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                detail = ""
            detail = " ".join(str(detail).split())[:300]
            raise GeminiExtractionError(f"Gemini rejected the extraction request (HTTP {response.status_code}). {detail or 'Check the image, model access, and structured output request.'}")
        try:
            return response.json()
        except ValueError as exc:
            raise GeminiExtractionError("Gemini returned an invalid response. Please try again.") from exc

    try:
        detection = await generate(_prompt(), _response_schema())
        detection_text = "\n".join(
            part["text"] for candidate in detection.get("candidates", [])
            for part in candidate.get("content", {}).get("parts", [])
            if isinstance(part.get("text"), str)
        )
        detected_type = json.loads(detection_text).get("document_type", "other")
    except (ValueError, TypeError, KeyError) as exc:
        raise GeminiExtractionError("Gemini could not identify this document type. Try a clearer image.") from exc
    if detected_type not in DOCUMENT_MODELS:
        # A low-confidence visual classification is not a rejection. Run OCR on
        # the original-resolution image and classify from document text/labels.
        ocr_lines: list[OCRLine] = []
        try:
            from app.services.image_processing import decode_image

            original_image = decode_image(image_bytes, mime_type)
            rotations = (None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE)
            for rotation in rotations:
                candidate_image = cv2.rotate(original_image, rotation) if rotation is not None else original_image
                ocr_lines = extract_ocr_lines(candidate_image)
                if classify_document_from_text("\n".join(line.text for line in ocr_lines)):
                    break
                # If OCR found text on the original orientation, don't spend
                # three additional inference passes unless it was blank.
                if rotation is None and any(len(line.text.strip()) >= 3 for line in ocr_lines):
                    break
        except (OCRDependencyError, ValueError):
            pass
        ocr_text = "\n".join(line.text for line in ocr_lines)
        detected_type = classify_document_from_text(ocr_text) if ocr_text else None
        if detected_type is None:
            try:
                retry = await generate(
                    _prompt() + "\nOCR text from the document:\n" + ocr_text[:12000],
                    _response_schema(),
                )
                retry_text = "\n".join(
                    part["text"] for candidate in retry.get("candidates", [])
                    for part in candidate.get("content", {}).get("parts", [])
                    if isinstance(part.get("text"), str)
                )
                detected_type = json.loads(retry_text).get("document_type", "other")
            except (GeminiExtractionError, ValueError, TypeError, KeyError):
                detected_type = None
        if detected_type not in DOCUMENT_MODELS:
            raise GeminiExtractionError(
                "Could not identify this image as a supported Nepal citizenship certificate, passport, driving license, or National Identity Card. Ensure the document labels and text are readable."
            )
    body = await generate(_prompt(detected_type), _response_schema(detected_type))

    try:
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
    document_type = payload.get("document_type", "other")
    if document_type not in (*DOCUMENT_MODELS, "other"):
        document_type = "other"
    for key in CitizenshipFields.model_fields:
        setattr(fields, key, _candidate_field(returned_fields.get(key), document_id, line_indices))

    common_returned = payload.get("common_fields", {})
    if not isinstance(common_returned, dict):
        common_returned = {}
    common_values = {}
    for key, model_field in CommonPersonalFields.model_fields.items():
        candidate = _candidate_field(common_returned.get(key), document_id, line_indices)
        if model_field.annotation is ExtractedDateField:
            raw = common_returned.get(key, {})
            raw = raw if isinstance(raw, dict) else {}
            candidate = ExtractedDateField(**candidate.model_dump(), calendar=raw.get("calendar"), normalized_date=raw.get("normalized_date"))
        common_values[key] = candidate

    selected_model = DOCUMENT_MODELS.get(document_type)
    document_values: dict[str, Any] = {}
    if selected_model:
        for key, model_field in selected_model.model_fields.items():
            raw = returned_fields.get(key)
            candidate = _candidate_field(raw, document_id, line_indices)
            if model_field.annotation is ExtractedDateField:
                raw = raw if isinstance(raw, dict) else {}
                candidate = ExtractedDateField(**candidate.model_dump(), calendar=raw.get("calendar"), normalized_date=raw.get("normalized_date"))
            document_values[key] = candidate

    # Map old citizenship values into universal fields only when the new universal
    # candidate was not returned, preserving the legacy fields as the source of truth.
    legacy_to_common = {"full_name": fields.full_name_ne if fields.full_name_ne.normalized_value else fields.full_name_en,
                        "gender": fields.gender, "address": fields.permanent_address,
                        "document_number": fields.citizenship_number}
    for key, legacy in legacy_to_common.items():
        if common_values[key].status == FieldStatus.MISSING and legacy.normalized_value:
            common_values[key] = legacy.model_copy(deep=True)
    if common_values["date_of_birth"].status == FieldStatus.MISSING:
        legacy_date = fields.date_of_birth_bs if fields.date_of_birth_bs.normalized_value else fields.date_of_birth_ad
        if legacy_date.normalized_value:
            calendar = "BS" if legacy_date is fields.date_of_birth_bs else "AD"
            common_values["date_of_birth"] = ExtractedDateField(
                **legacy_date.model_dump(), calendar=calendar, normalized_date=None,
            )

    return CitizenshipExtraction(
        document_id=document_id,
        document_type=document_type,
        raw_ocr_text=raw_lines,
        fields=fields,
        common_fields=CommonPersonalFields(**common_values),
        document_fields=document_values,
        warnings=[str(item)[:300] for item in payload.get("warnings", []) if isinstance(item, str)][:20],
    )


async def extract_with_deepseek(
    image_bytes: bytes, mime_type: str, api_key: str
) -> CitizenshipExtraction:
    """Run local OCR, then send only OCR text to DeepSeek's JSON chat API."""
    from app.services.image_processing import decode_image

    try:
        image = decode_image(image_bytes, mime_type)
        lines = extract_ocr_lines(image)
        if not lines:
            raise GeminiExtractionError("Local OCR found no readable text. Try a sharper, well-lit image.")
    except OCRDependencyError as exc:
        raise GeminiExtractionError(str(exc)) from exc
    except ValueError as exc:
        raise GeminiExtractionError(str(exc)) from exc

    ocr_text = "\n".join(line.text for line in lines)[:18000]
    detected_type = classify_document_from_text(ocr_text)
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-flash").strip() or "deepseek-flash"
    endpoint = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/") + "/chat/completions"
    if detected_type:
        extraction_prompt = _prompt(detected_type)
        schema = _response_schema(detected_type)
        messages = [
            {"role": "system", "content": "Extract identity document fields only from supplied OCR text. Preserve source text. Never infer absent values. Return valid JSON matching the requested keys."},
            {"role": "user", "content": f"{extraction_prompt}\n\nOCR text:\n{ocr_text}\n\nRequired JSON key schema:\n{json.dumps(schema, ensure_ascii=False)}"},
        ]
    else:
        messages = [
            {"role": "system", "content": "Classify Nepal identity documents using multiple text labels and document structure, not page dimensions. A4 printed/scanned National Identity Cards are valid. Return JSON only."},
            {"role": "user", "content": f"Classify as citizenship, passport, driving_license, national_identity_card, or other. OCR text:\n{ocr_text}\nReturn {{\"document_type\": \"...\"}}."},
        ]

    async def call(messages: list[dict[str, str]]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=10)) as client:
                response = await client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": model, "messages": messages, "response_format": {"type": "json_object"}, "temperature": 0},
                )
        except httpx.TimeoutException as exc:
            raise GeminiExtractionError("DeepSeek request timed out. Retry with a clearer or smaller image.") from exc
        except httpx.HTTPError as exc:
            raise GeminiExtractionError("Could not connect to DeepSeek. Check the backend network connection.") from exc
        if response.status_code in {401, 403}:
            raise GeminiExtractionError("DeepSeek rejected DEEPSEEK_API_KEY. Check the server-side key configuration.")
        if response.status_code == 429:
            raise GeminiExtractionError("DeepSeek rate limit or quota reached. Try again later.")
        if response.status_code >= 400:
            try:
                detail = response.json().get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                detail = ""
            raise GeminiExtractionError(f"DeepSeek request failed (HTTP {response.status_code}): {' '.join(str(detail).split())[:250] or 'Check model access and request format.'}")
        try:
            return response.json()
        except ValueError as exc:
            raise GeminiExtractionError("DeepSeek returned an invalid response.") from exc

    result = await call(messages)
    try:
        content = result["choices"][0]["message"]["content"]
        payload = json.loads(content)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise GeminiExtractionError("DeepSeek returned unreadable JSON. Please retry the document.") from exc

    if detected_type is None:
        detected_type = payload.get("document_type")
        if detected_type not in DOCUMENT_MODELS:
            raise GeminiExtractionError("Could not identify the uploaded image as a supported Nepal identity document from its OCR text.")
        prompt = _prompt(detected_type)
        schema = _response_schema(detected_type)
        result = await call([
            {"role": "system", "content": "Extract identity document fields only from supplied OCR text. Preserve source text. Never infer absent values. Return valid JSON."},
            {"role": "user", "content": f"{prompt}\n\nOCR text:\n{ocr_text}\n\nRequired JSON key schema:\n{json.dumps(schema, ensure_ascii=False)}"},
        ])
        try:
            payload = json.loads(result["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise GeminiExtractionError("DeepSeek returned unreadable extraction JSON.") from exc

    document_id = uuid4()
    raw_lines = lines[:300]
    line_indices: dict[str, list[int]] = {}
    for index, line in enumerate(raw_lines):
        line_indices.setdefault(normalize_candidate(line.text), []).append(index)
    returned_fields = payload.get("fields", {}) if isinstance(payload.get("fields"), dict) else {}
    fields = CitizenshipFields()
    for key in CitizenshipFields.model_fields:
        setattr(fields, key, _candidate_field(returned_fields.get(key), document_id, line_indices))
    common_raw = payload.get("common_fields", {}) if isinstance(payload.get("common_fields"), dict) else {}
    common_values: dict[str, Any] = {}
    for key, model_field in CommonPersonalFields.model_fields.items():
        raw = common_raw.get(key)
        candidate = _candidate_field(raw, document_id, line_indices)
        if model_field.annotation is ExtractedDateField:
            raw = raw if isinstance(raw, dict) else {}
            candidate = ExtractedDateField(**candidate.model_dump(), calendar=raw.get("calendar"), normalized_date=raw.get("normalized_date"))
        common_values[key] = candidate
    selected = DOCUMENT_MODELS[detected_type]
    document_values: dict[str, Any] = {}
    for key, model_field in selected.model_fields.items():
        raw = returned_fields.get(key)
        candidate = _candidate_field(raw, document_id, line_indices)
        if model_field.annotation is ExtractedDateField:
            raw = raw if isinstance(raw, dict) else {}
            candidate = ExtractedDateField(**candidate.model_dump(), calendar=raw.get("calendar"), normalized_date=raw.get("normalized_date"))
        document_values[key] = candidate
    if detected_type == "citizenship":
        fallback = {"full_name": fields.full_name_ne if fields.full_name_ne.normalized_value else fields.full_name_en,
                    "gender": fields.gender, "address": fields.permanent_address,
                    "document_number": fields.citizenship_number}
        for key, value in fallback.items():
            if common_values[key].status == FieldStatus.MISSING and value.normalized_value:
                common_values[key] = value.model_copy(deep=True)
    return CitizenshipExtraction(
        document_id=document_id,
        document_type=detected_type,
        raw_ocr_text=raw_lines,
        fields=fields,
        common_fields=CommonPersonalFields(**common_values),
        document_fields=document_values,
        warnings=["Extracted from local OCR text by DeepSeek; verify every value against the document."],
    )
