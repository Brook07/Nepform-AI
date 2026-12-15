"""Document-specific field schemas and OCR-grounded parsing helpers."""

from __future__ import annotations

from typing import Any

from app.schemas.documents import (
    CitizenshipDocumentFields,
    LegacyDocumentFields,
    CommonPersonalFields,
    DrivingLicenseDocumentFields,
    ExtractedField,
    FieldProvenance,
    FieldStatus,
    NationalIdDocumentFields,
    OCRLine,
    PassportDocumentFields,
)
from app.services.normalization import normalize_candidate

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
    "national_identity_card": "Nepal National Identity Card, including physical cards and A4 printed, scanned, photocopied, or photographed copies. Recognize Nepali and English labels; extract only visible values.",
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


def classify_document_from_text(text: str) -> str | None:
    """Classify from multiple content cues instead of image dimensions."""
    folded = " ".join(text.casefold().split())
    nid_identifiers = DOCUMENT_TEXT_CUES["national_identity_card"][:7]
    if any(cue.casefold() in folded for cue in nid_identifiers):
        return "national_identity_card"
    specific = {kind: cues for kind, cues in DOCUMENT_TEXT_CUES.items() if kind != "national_identity_card"}
    scores = {kind: sum(cue.casefold() in folded for cue in cues) for kind, cues in specific.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= 2 else None


def _response_schema(document_type: str | None = None) -> dict[str, Any]:
    """Describe the field structure for local prompt generation."""
    candidate = {
        "type": "OBJECT",
        "properties": {
            "original_text": {"type": "STRING"},
            "status": {"type": "STRING", "enum": ["found", "missing", "unreadable", "not_applicable"]},
            "alternatives": {"type": "ARRAY", "items": {"type": "STRING"}},
            "calendar": {"type": "STRING", "enum": ["BS", "AD", "unknown"]},
            "normalized_date": {"type": "STRING"},
            "confidence": {"type": "NUMBER"},
            "source_line_indices": {"type": "ARRAY", "items": {"type": "INTEGER"}},
            "source_evidence": {"type": "ARRAY", "items": {"type": "STRING"}},
            "correction_reason": {"type": "STRING"},
        },
        "required": ["original_text", "status", "alternatives"],
    }
    if document_type is None:
        return {"type": "OBJECT", "properties": {"document_type": {"type": "STRING", "enum": [*DOCUMENT_MODELS, "other"]}}, "required": ["document_type"]}
    selected = DOCUMENT_MODELS[document_type]
    field_properties = {key: candidate for key in selected.model_fields}
    if document_type == "citizenship":
        field_properties.update({key: candidate for key in LegacyDocumentFields.model_fields})
    return {
        "type": "OBJECT",
        "properties": {
            "document_type": {"type": "STRING", "enum": [document_type]},
            "common_fields": {"type": "OBJECT", "properties": {key: candidate for key in CommonPersonalFields.model_fields}, "required": list(CommonPersonalFields.model_fields)},
            "fields": {"type": "OBJECT", "properties": field_properties, "required": list(field_properties)},
        },
        "required": ["document_type", "common_fields", "fields"],
    }


def _candidate_field(value: Any, document_id: Any, line_indices: dict[str, list[int]], method: str = "qwen") -> ExtractedField:
    item = value if isinstance(value, dict) else {}
    original = item.get("original_text")
    original = original.strip() if isinstance(original, str) else None
    try:
        status = FieldStatus(item.get("status", "missing"))
    except (TypeError, ValueError):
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
    safe_alternatives = [normalize_candidate(entry) for entry in alternatives if isinstance(entry, str) and entry.strip()][:3]
    max_index = max((max(indices) for indices in line_indices.values() if indices), default=-1)
    supplied = item.get("source_line_indices")
    matching = sorted({index for index in supplied if isinstance(index, int) and not isinstance(index, bool) and 0 <= index <= max_index}) if isinstance(supplied, list) else []
    if original and not matching:
        normalized_original = normalize_candidate(original)
        matching = [index for line, indices in line_indices.items() if normalized_original in line for index in indices]
    confidence = item.get("confidence")
    if not isinstance(confidence, (int, float)):
        confidence = None
    else:
        confidence = max(0.0, min(1.0, float(confidence)))
    return ExtractedField(
        status=status,
        original_text=original,
        normalized_value=normalized,
        confidence=confidence,
        alternatives=safe_alternatives,
        source=FieldProvenance(document_id=document_id, line_indices=matching, method=method),
    )
