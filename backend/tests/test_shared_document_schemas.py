"""Shared schema coverage for the supported document families."""

import pytest

from app.schemas.citizenship import (
    CitizenshipDocumentFields,
    CommonPersonalFields,
    DrivingLicenseDocumentFields,
    ExtractedDateField,
    FieldStatus,
    NationalIdDocumentFields,
    PassportDocumentFields,
)
from app.services.gemini_extraction import DOCUMENT_MODELS, _candidate_field, _response_schema


@pytest.mark.parametrize("model", [CitizenshipDocumentFields, PassportDocumentFields, DrivingLicenseDocumentFields, NationalIdDocumentFields])
def test_document_schema_includes_every_expected_field_with_missing_defaults(model):
    result = model()
    assert set(type(result).model_fields) == set(model.model_fields)
    assert all(getattr(result, key).status == FieldStatus.MISSING for key in model.model_fields)


def test_common_fields_are_present_and_dob_keeps_calendar_and_normalized_date():
    assert set(CommonPersonalFields.model_fields) == {
        "full_name", "date_of_birth", "gender", "address", "nationality", "document_number",
    }
    date = ExtractedDateField(
        status="found", original_text="२०५०/०५/१०", normalized_value="2050/05/10",
        calendar="BS", normalized_date=None,
    )
    assert date.source_text == "२०५०/०५/१०"
    assert date.calendar == "BS"
    assert date.normalized_date is None


def test_ambiguous_dob_stays_unreadable_and_preserves_source_and_alternatives():
    candidate = _candidate_field(
        {"original_text": "01/02/03", "status": "unreadable", "alternatives": ["01/02/03", "2003-02-01"], "confidence": 0.4},
        "00000000-0000-0000-0000-000000000001",
        {},
    )
    assert candidate.status == FieldStatus.UNREADABLE
    assert candidate.original_text == candidate.source_text == "01/02/03"
    assert candidate.alternatives == ["01/02/03", "2003-02-01"]
    assert candidate.confidence == 0.4


def test_gemini_schema_contains_all_four_document_types_and_common_fields():
    schema = _response_schema("citizenship")
    assert set(DOCUMENT_MODELS) == {"citizenship", "passport", "driving_license", "national_identity_card"}
    assert set(schema["properties"]["common_fields"]["properties"]) == set(CommonPersonalFields.model_fields)
    assert "document_number" in schema["properties"]["common_fields"]["required"]
