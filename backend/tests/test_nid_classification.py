"""NID recognition must depend on content, not physical card geometry."""

import pytest

from app.services.gemini_extraction import classify_document_from_text


@pytest.mark.parametrize("presentation", [
    "National Identity Card\nNational Identity Number: 123\nName: Sample\nDate of Birth: 2050/01/02",
    "राष्ट्रिय परिचयपत्र\nपरिचयपत्र नम्बर: १२३\nनाम: नमुना\nजन्म मिति: २०५०/०१/०२",
    "National Identity Number: 123\nनाम: नमुना\nस्थायी ठेगाना: परीक्षण",
])
def test_identifies_physical_or_a4_nid_text_independent_of_image_layout(presentation):
    assert classify_document_from_text(presentation) == "national_identity_card"


def test_does_not_classify_unrelated_image_text_as_nid():
    assert classify_document_from_text("A4 landscape invoice\nTotal: 1200\nDate: 2025-02-03") is None


def test_other_nepali_identity_types_still_classify_from_their_text():
    assert classify_document_from_text("Passport\nPassport No: P123\nNationality: Nepal") == "passport"
    assert classify_document_from_text("Driving License\nLicense No: 123\nCategory: A") == "driving_license"
