"""Rule-based extraction and normalization tests with synthetic OCR lines."""

from uuid import uuid4

from app.schemas.citizenship import FieldStatus, OCRLine
from app.services.extraction import extract_citizenship


def test_extracts_bilingual_citizenship_fields_and_preserves_source() -> None:
    document_id = uuid4()
    lines = [
        OCRLine(text="नाम थर: नमुना व्यक्ति", confidence=0.94),
        OCRLine(text="Full Name: Sample Person", confidence=0.91),
        OCRLine(text="जन्म मिति: २०५०/०५/१०", confidence=0.89),
        OCRLine(text="Date of Birth (AD): 1993/08/26", confidence=0.93),
        OCRLine(text="Citizenship No.: ०१-०२-००३", confidence=0.72),
        OCRLine(text="लिङ्ग: महिला"),
        OCRLine(text="बुबाको नाम: नमुना पिता"),
        OCRLine(text="आमाको नाम: नमुना माता"),
        OCRLine(text="स्थायी ठेगाना: नमुना टोल"),
        OCRLine(text="जिल्ला: परीक्षण"),
        OCRLine(text="नगरपालिका: नमुना नगरपालिका"),
        OCRLine(text="वडा नं: ०५"),
        OCRLine(text="जारी गर्ने कार्यालय: जिल्ला प्रशासन कार्यालय, नमुना"),
        OCRLine(text="जारी मिति: २०६०/०१/०२"),
        OCRLine(text="Issue Date (AD): 2003/04/15"),
    ]

    result = extract_citizenship(lines, document_id)
    fields = result.fields

    assert fields.full_name_ne.normalized_value == "नमुना व्यक्ति"
    assert fields.full_name_ne.original_text == "नाम थर: नमुना व्यक्ति"
    assert fields.full_name_ne.language == "ne"
    assert fields.full_name_en.normalized_value == "Sample Person"
    assert fields.date_of_birth_bs.normalized_value == "2050/05/10"
    assert fields.date_of_birth_ad.normalized_value == "1993/08/26"
    assert fields.date_of_birth_bs.normalized_value != fields.date_of_birth_ad.normalized_value
    assert fields.citizenship_number.normalized_value == "01-02-003"
    assert fields.gender.normalized_value == "महिला"
    assert fields.father_name.normalized_value == "नमुना पिता"
    assert fields.mother_name.normalized_value == "नमुना माता"
    assert fields.permanent_address.normalized_value == "नमुना टोल"
    assert fields.district.normalized_value == "परीक्षण"
    assert fields.municipality.normalized_value == "नमुना नगरपालिका"
    assert fields.ward_number.normalized_value == "05"
    assert fields.issuing_authority.normalized_value == "जिल्ला प्रशासन कार्यालय, नमुना"
    assert fields.issue_date_bs.normalized_value == "2060/01/02"
    assert fields.issue_date_ad.normalized_value == "2003/04/15"
    assert fields.date_of_birth_bs.confidence == 0.89
    assert fields.date_of_birth_bs.source.document_id == document_id
    assert fields.date_of_birth_bs.source.line_indices == [2]
    assert fields.date_of_birth_bs.user_verified is False


def test_missing_unreadable_and_not_applicable_are_distinct() -> None:
    result = extract_citizenship(
        [
            "Citizenship No.: XXX",
            "Mother's Name: N/A",
            "जन्म मिति:",
            "District: परीक्षण",
        ],
        uuid4(),
    )

    assert result.fields.citizenship_number.status == FieldStatus.UNREADABLE
    assert result.fields.mother_name.status == FieldStatus.NOT_APPLICABLE
    assert result.fields.date_of_birth_bs.status == FieldStatus.UNREADABLE
    assert result.fields.father_name.status == FieldStatus.MISSING
    assert result.fields.father_name.normalized_value is None


def test_duplicate_label_candidates_keep_alternatives() -> None:
    result = extract_citizenship(
        ["District: पहिलो", "District: दोस्रो"], uuid4()
    )

    assert result.fields.district.normalized_value == "पहिलो"
    assert result.fields.district.alternatives == ["दोस्रो"]
