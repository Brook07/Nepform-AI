"""Conservative bilingual matching tests with synthetic confirmed profile values."""

import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import app.api.forms as forms_api
from app.schemas.citizenship import ExtractedField, FieldStatus
from app.schemas.forms import DetectedField, FormMatchRequest
from app.services.form_matching import match_fields


def confirmed(value: str) -> ExtractedField:
    return ExtractedField(
        status=FieldStatus.FOUND, normalized_value=value, original_text=value,
        user_verified=True,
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
