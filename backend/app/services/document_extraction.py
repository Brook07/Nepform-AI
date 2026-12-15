"""Build validated, provenance-aware results from local Qwen output."""

from __future__ import annotations

import math
from typing import Any
from uuid import uuid4

from app.schemas.documents import (
    DocumentExtraction,
    LegacyDocumentFields,
    CommonPersonalFields,
    ExtractedDateField,
    FieldStatus,
    OCRLine,
)
from app.services.document_schemas import DOCUMENT_MODELS, _candidate_field
from app.services.nepali_validation import validate_date, validate_document_number, values_conflict
from app.services.normalization import normalize_candidate


class DocumentExtractionError(ValueError):
    """Local model output is missing required structured data."""


def build_extraction(
    payload: dict[str, Any],
    document_type: str,
    lines: list[OCRLine],
    *,
    original_lines: list[OCRLine] | None = None,
) -> DocumentExtraction:
    """Validate local model values and attach evidence/confidence/provenance."""
    document_id = uuid4()
    line_indices: dict[str, list[int]] = {}
    for index, line in enumerate(lines):
        line_indices.setdefault(normalize_candidate(line.text), []).append(index)

    raw_fields = payload.get("fields")
    raw_common = payload.get("common_fields")
    if not isinstance(raw_fields, dict) or not isinstance(raw_common, dict):
        raise DocumentExtractionError("response must contain object-valued common_fields and fields")
    if document_type not in DOCUMENT_MODELS:
        raise DocumentExtractionError("response document type is unsupported")

    def make_field(raw: Any, is_date: bool = False, field_name: str | None = None):
        item = raw if isinstance(raw, dict) else {}
        confidence = item.get("confidence")
        if isinstance(confidence, (int, float)) and not math.isfinite(float(confidence)):
            item = {**item, "confidence": None}
        candidate = _candidate_field(item, document_id, line_indices)
        indices = candidate.source.line_indices if candidate.source else []
        evidence_lines = [lines[index] for index in indices if 0 <= index < len(lines)]
        original_indices: list[int] = []
        if original_lines is None:
            original_indices = list(indices)
        else:
            for refined_index in indices:
                if 0 <= refined_index < len(lines):
                    mapped = lines[refined_index].source_line_indices
                    original_indices.extend(mapped or ([refined_index] if refined_index < len(original_lines) else []))
        original_indices = sorted(set(original_indices))
        source_lines = original_lines or lines
        original_ocr = " ".join(source_lines[index].text for index in original_indices if 0 <= index < len(source_lines))
        refined_evidence = " ".join(line.text for line in evidence_lines)

        # An uncited or unsupported value cannot become a usable candidate.
        if candidate.normalized_value and (
            not evidence_lines
            or normalize_candidate(candidate.original_text or "") not in normalize_candidate(refined_evidence)
        ):
            candidate.status = FieldStatus.UNREADABLE
            candidate.normalized_value = None

        candidate.field_name = field_name
        candidate.original_ocr_text = original_ocr or None
        candidate.source_evidence = [line.text for line in evidence_lines]
        candidate.ocr_confidence = min(
            (source_lines[index].confidence for index in original_indices if 0 <= index < len(source_lines) and source_lines[index].confidence is not None),
            default=None,
        )
        candidate.bounding_box = source_lines[original_indices[0]].bounding_box if original_indices and original_indices[0] < len(source_lines) else None
        if original_lines is not None and candidate.source:
            candidate.source.line_indices = original_indices
        reason = item.get("correction_reason")
        candidate.correction_reason = reason.strip()[:300] if isinstance(reason, str) and reason.strip() else None

        if is_date:
            calendar_value = item.get("calendar")
            if isinstance(calendar_value, str):
                folded = calendar_value.casefold().replace(".", "").strip()
                if folded in {"bs", "b s", "bikram sambat", "bikram samvat", "विक्रम संवत"}:
                    calendar_value = "BS"
                elif folded in {"ad", "a d", "gregorian", "english"}:
                    calendar_value = "AD"
                else:
                    calendar_value = "unknown"
            else:
                calendar_value = "unknown"
            normalized_date = item.get("normalized_date")
            return ExtractedDateField(
                **candidate.model_dump(),
                calendar=calendar_value,
                normalized_date=normalized_date if isinstance(normalized_date, str) else None,
            )
        return candidate

    common_values = {
        key: make_field(raw_common.get(key), model_field.annotation is ExtractedDateField, key)
        for key, model_field in CommonPersonalFields.model_fields.items()
    }
    model = DOCUMENT_MODELS[document_type]
    document_values = {
        key: make_field(raw_fields.get(key), model_field.annotation is ExtractedDateField, key)
        for key, model_field in model.model_fields.items()
    }

    legacy_fields = LegacyDocumentFields()
    if document_type == "citizenship":
        for key in LegacyDocumentFields.model_fields:
            legacy_fields_value = document_values.get(key) or _candidate_field(raw_fields.get(key), document_id, line_indices)
            setattr(legacy_fields, key, legacy_fields_value)
        if common_values["document_number"].normalized_value is None:
            common_values["document_number"] = legacy_fields.citizenship_number

    confidence_map: dict[str, float | None] = {}
    review_reasons: set[str] = set()
    review_ocr_lines = original_lines or lines
    for group, values in (("common_fields", common_values), ("document_fields", document_values)):
        for key, field in values.items():
            full_key = f"{group}.{key}"
            confidence_map[full_key] = field.confidence
            source_indices = field.source.line_indices if field.source else []
            if any(review_ocr_lines[index].low_confidence for index in source_indices if 0 <= index < len(review_ocr_lines)):
                review_reasons.add(f"{full_key} uses low-confidence OCR text")
            if field.status == FieldStatus.FOUND and (field.confidence is None or field.confidence < 0.65):
                review_reasons.add(f"{full_key} has low or unavailable uncalibrated model confidence")
            if field.status == FieldStatus.UNREADABLE:
                review_reasons.add(f"{full_key} needs manual reading")
            if "date_of_birth" in key and (field.alternatives or field.status == FieldStatus.UNREADABLE):
                review_reasons.add(f"{full_key} has an ambiguous date of birth")
            if field.status == FieldStatus.FOUND and "date" in key and isinstance(field, ExtractedDateField):
                if validate_date(field.original_text or "", field.calendar) is False:
                    review_reasons.add(f"{full_key} has an invalid date format or calendar value")
            if field.status == FieldStatus.FOUND and any(token in key for token in ("number", "citizenship", "passport", "license")):
                if validate_document_number(field.original_text or "") is False:
                    review_reasons.add(f"{full_key} has an unusual document-number format")

    for key in set(common_values).intersection(document_values):
        if values_conflict([common_values[key].original_text or "", document_values[key].original_text or ""]):
            review_reasons.add(f"common_fields.{key} conflicts with document_fields.{key}")

    common_model = CommonPersonalFields(**common_values)
    warnings = payload.get("warnings", [])
    warnings = [" ".join(item.split())[:300] for item in warnings if isinstance(item, str)][:20] if isinstance(warnings, list) else []
    return DocumentExtraction(
        document_id=document_id,
        document_type=document_type,
        raw_ocr_text=original_lines or lines,
        refined_ocr_text=lines if original_lines is not None else [],
        fields=legacy_fields,
        common_fields=common_model,
        document_fields=document_values,
        warnings=warnings,
        extracted_data={
            "common_fields": common_model.model_dump(mode="json"),
            "document_fields": {key: value.model_dump(mode="json") for key, value in document_values.items()},
        },
        field_confidence=confidence_map,
        review_required=bool(review_reasons),
        review_reasons=sorted(review_reasons),
    )
