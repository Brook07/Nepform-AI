"""Conservative bilingual matching tests with synthetic confirmed profile values."""

import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import app.api.forms as forms_api
from app.schemas.citizenship import ExtractedDateField, ExtractedField, FieldStatus
from app.schemas.forms import DetectedField, FormMatchRequest
from app.services.form_matching import match_fields


def confirmed(value: str) -> ExtractedField:
    return ExtractedField(
        status=FieldStatus.FOUND, normalized_value=value, original_text=value,
        user_verified=True,
    )


def confirmed_date(value: str, calendar: str) -> ExtractedDateField:
    return ExtractedDateField(
        status=FieldStatus.FOUND, normalized_value=value, original_text=value,
        calendar=calendar, user_verified=True,
    )


class FakeSimilarity:
    model_name = "fake-test-model"

    def __init__(self, scores: list[float]):
        self.scores = scores

    def similarities(self, query: str, candidates: list[str]) -> list[float]:
        return self.scores


def test_dictionary_matches_nepali_english_and_mixed_labels():
    profile = {
        "full_name_ne": confirmed("नमूना व्यक्ति"),
        "date_of_birth_bs": confirmed("२०५०/०५/१०"),
        "citizenship_number": confirmed("१२-३४५-६७८९०"),
    }
    fields = [
        DetectedField(field_id="a", control_type="input", label="पूरा नाम"),
        DetectedField(field_id="b", control_type="input", label="जन्म मिति"),
        DetectedField(field_id="c", control_type="input", label="Citizenship Number / नागरिकता नम्बर"),
    ]
    matches = match_fields(fields, profile)
    assert [item.suggested_profile_field for item in matches] == [
        "full_name_ne", "date_of_birth_bs", "citizenship_number",
    ]
    assert all(item.method == "dictionary" and item.compatibility == "compatible" for item in matches)


def test_semantic_match_requires_threshold_and_margin():
    fields = [DetectedField(field_id="a", control_type="input", label="Applicant's legal name")]
    profile = {"full_name_en": confirmed("Synthetic Person")}
    descriptions_count = 15
    scores = [0.2, 0.91] + [0.2] * (descriptions_count - 2)
    matched = match_fields(fields, profile, FakeSimilarity(scores))[0]
    assert matched.suggested_profile_field == "full_name_en"
    assert matched.method == "semantic"
    assert matched.confidence == 0.91

    ambiguous = match_fields(fields, profile, FakeSimilarity([0.81, 0.79] + [0.1] * (descriptions_count - 2)))[0]
    assert ambiguous.suggested_profile_field is None
    assert ambiguous.method == "none"


def test_generic_date_unmatched_missing_value_and_incompatible_type():
    generic = DetectedField(field_id="a", control_type="input", label="Date")
    missing = DetectedField(field_id="b", control_type="input", label="Gender")
    html_date = DetectedField(field_id="c", control_type="input", label="Date of Birth", input_type="date")
    profile = {"date_of_birth_bs": confirmed("२०५०/०५/१०")}
    results = match_fields([generic, missing, html_date], profile)
    assert results[0].suggested_profile_field is None
    assert results[1].compatibility == "unmatched"
    assert results[1].eligible_for_review is False
    assert results[2].compatibility == "incompatible"
    assert results[2].eligible_for_review is False


def test_select_requires_matching_option():
    field = DetectedField(field_id="g", control_type="select", label="Gender", options=["Male", "Female"])
    result = match_fields([field], {"gender": confirmed("अन्य")})[0]
    assert result.compatibility == "incompatible"
    assert not result.eligible_for_review


def test_context_attributes_match_profile_and_report_confidence_states():
    context_field = DetectedField(
        field_id="legal-name", control_type="input", input_type="text",
        label="Applicant legal name", context="Personal information", aria_label="Full name in English",
    )
    matched = match_fields([context_field], {"full_name_en": confirmed("Synthetic Person")})[0]
    assert matched.semantic_category == "full_name_en"
    assert matched.confidence_band == "high"
    assert matched.supported is True
    assert matched.has_profile_value is True
    assert matched.eligible_for_review is True

    semantic_field = DetectedField(field_id="x", control_type="input", label="Applicant legal identity")
    medium = match_fields(
        [semantic_field], {
            "full_name_en": confirmed("Synthetic Person"),
            "full_name_ne": confirmed("नमूना व्यक्ति"),
        },
        FakeSimilarity([0.80] + [0.1] * 30),
    )[0]
    low = match_fields(
        [semantic_field], {
            "full_name_en": confirmed("Synthetic Person"),
            "full_name_ne": confirmed("नमूना व्यक्ति"),
        },
        FakeSimilarity([0.60] + [0.1] * 30),
    )[0]
    assert medium.confidence_band == "medium" and medium.eligible_for_review
    assert low.confidence_band == "low" and not low.eligible_for_review


def test_profile_fallbacks_and_input_type_compatibility():
    fields = [
        DetectedField(field_id="name", control_type="input", label="Full name"),
        DetectedField(field_id="email", control_type="input", label="Email address", input_type="email"),
        DetectedField(field_id="phone", control_type="input", label="Mobile number", input_type="tel"),
        DetectedField(field_id="gender", control_type="input", label="Gender", context="Personal details", input_type="radio", options=["Male", "Female"]),
    ]
    profile = {
        "common_fields.full_name": confirmed("Synthetic Person"),
        "email_address": confirmed("person@example.test"),
        "phone_number": confirmed("+977 9800000000"),
        "common_fields.gender": confirmed("Female"),
    }
    matches = match_fields(fields, profile)
    assert matches[0].suggested_value == "Synthetic Person"
    assert matches[1].compatibility == "compatible"
    assert matches[2].compatibility == "compatible"
    assert matches[3].compatibility == "compatible" and matches[3].supported


def test_unverified_values_are_never_returned_as_autofill_suggestions():
    unverified = ExtractedField(
        status=FieldStatus.FOUND, normalized_value="Unreviewed Candidate",
        original_text="Unreviewed Candidate", user_verified=False,
    )
    field = DetectedField(field_id="name", control_type="input", label="Full Name")
    result = match_fields([field], {"full_name_en": unverified})[0]
    assert result.suggested_value is None
    assert result.has_profile_value is False
    assert result.eligible_for_review is False


def test_generic_date_control_uses_only_calendar_verified_profile_dates():
    field = DetectedField(field_id="dob", control_type="input", input_type="date", label="Date of Birth")
    gregorian = match_fields([field], {"common_fields.date_of_birth": confirmed_date("2000-01-02", "AD")})[0]
    bikram = match_fields([field], {"common_fields.date_of_birth": confirmed_date("२०५६/०९/१८", "BS")})[0]
    assert gregorian.suggested_profile_field == "date_of_birth_ad"
    assert gregorian.suggested_value == "2000-01-02" and gregorian.eligible_for_review
    assert bikram.compatibility == "incompatible" and not bikram.eligible_for_review


def test_match_endpoint_reads_profile_and_returns_model_name(monkeypatch):
    profile = SimpleNamespace(fields={"full_name_en": confirmed("Synthetic Person")})
    class Store:
        def get_profile(self):
            return profile
    fake = FakeSimilarity([0.1, 0.95] + [0.1] * 13)
    monkeypatch.setattr(forms_api, "get_semantic_model", lambda: fake)
    monkeypatch.setattr(forms_api, "SQLiteStore", lambda: Store())
    app = FastAPI()
    app.include_router(forms_api.router)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/forms/match", json={"fields": [{
                "field_id": "name", "control_type": "input", "label": "Applicant legal name in English",
            }]})

    response = asyncio.run(request())
    assert response.status_code == 200
    assert response.json()["matches"][0]["suggested_value"] == "Synthetic Person"
    assert response.json()["matches"][0]["confidence_band"] == "high"
    assert response.json()["model_name"] == "fake-test-model"


def test_match_endpoint_reports_semantic_model_unavailable(monkeypatch):
    monkeypatch.setattr(forms_api, "get_semantic_model", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    app = FastAPI()
    app.include_router(forms_api.router)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/forms/match", json={"fields": [{
                "field_id": "name", "control_type": "input", "label": "Applicant legal name in English",
            }]})

    response = asyncio.run(request())
    assert response.status_code == 503
    assert response.json()["detail"].startswith("Semantic matching model is unavailable")


def test_match_endpoint_rejects_invalid_confidence_threshold_configuration(monkeypatch):
    monkeypatch.setenv("NEPFORM_MATCH_LOW_THRESHOLD", "0.8")
    monkeypatch.setenv("NEPFORM_MATCH_MEDIUM_THRESHOLD", "0.7")
    monkeypatch.setattr(forms_api, "SQLiteStore", lambda: SimpleNamespace(get_profile=lambda: SimpleNamespace(fields={})))
    app = FastAPI()
    app.include_router(forms_api.router)

    async def request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/forms/match", json={"fields": []})

    response = asyncio.run(request())
    assert response.status_code == 500
    assert "ordered low <= medium <= high" in response.json()["detail"]
