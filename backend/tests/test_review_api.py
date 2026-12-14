"""Document review and profile API workflow tests using temporary SQLite."""

import asyncio
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

import app.api.documents as document_api
import app.api.profile as profile_api
from app.core.database import SQLiteStore
from app.schemas.citizenship import OCRLine
from app.services.extraction import extract_citizenship




def make_app(store: SQLiteStore) -> FastAPI:
    app = FastAPI()
    app.include_router(document_api.router)
    app.include_router(profile_api.router)

    async def provide_store() -> SQLiteStore:
        return store

    app.dependency_overrides[document_api.get_store] = provide_store
    app.dependency_overrides[profile_api.get_store] = provide_store
    return app


def test_review_confirm_read_and_delete_profile(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "review.sqlite3")
    document_id = uuid4()
    extraction = extract_citizenship(
        [OCRLine(text="Name: OCR Candidate", confidence=0.82)], document_id
    )
    store.save_document(extraction)
    app = make_app(store)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            initial = await client.get(f"/documents/{document_id}")
            edited = await client.patch(
                f"/documents/{document_id}/fields/full_name_en",
                json={"normalized_value": "Corrected Sample", "user_verified": True},
            )
            confirmed = await client.post("/profile/confirm", json={"document_ids": [str(document_id)]})
            profile = await client.get("/profile")
            deleted = await client.delete("/profile")
            remaining_document = await client.get(f"/documents/{document_id}")
            return initial, edited, confirmed, profile, deleted, remaining_document

    initial, edited, confirmed, profile, deleted, remaining_document = asyncio.run(workflow())
    assert initial.status_code == 200
    assert initial.json()["fields"]["full_name_en"]["original_text"] == "Name: OCR Candidate"
    assert edited.status_code == 200
    assert edited.json()["fields"]["full_name_en"]["original_text"] == "Name: OCR Candidate"
    assert edited.json()["fields"]["full_name_en"]["normalized_value"] == "Corrected Sample"
    assert confirmed.status_code == 200
    assert confirmed.json()["fields"]["full_name_en"]["user_verified"] is True
    assert profile.json()["fields"]["full_name_en"]["source"]["document_id"] == str(document_id)
    assert deleted.status_code == 204
    assert remaining_document.status_code == 200


def test_document_delete_removes_derived_profile_values(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "review.sqlite3")
    document_id = uuid4()
    extraction = extract_citizenship(["Name: Sample Person"], document_id)
    extraction.fields.full_name_en.user_verified = True
    store.save_document(extraction)
    store.confirm_profile([document_id])
    app = make_app(store)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            deleted = await client.delete(f"/documents/{document_id}")
            profile = await client.get("/profile")
            return deleted, profile

    deleted, profile = asyncio.run(workflow())
    assert deleted.status_code == 204
    assert profile.status_code == 200
    assert profile.json() == {"confirmed": False, "confirmed_at": None, "fields": {}}


def test_review_upload_persists_image_and_extracted_content(tmp_path, monkeypatch) -> None:
    store = SQLiteStore(tmp_path / "review-upload.sqlite3")
    app = make_app(store)
    monkeypatch.setenv("EXTRACTION_PROVIDER", "gemma")
    image = b"synthetic-image-bytes"
    monkeypatch.setattr(document_api, "decode_image", lambda data, mime: object())
    monkeypatch.setattr(document_api, "preprocess_for_ocr", lambda data, mime: object())
    monkeypatch.setattr(document_api, "extract_ocr_lines", lambda image: [OCRLine(text="Passport number P123")])

    async def extract(lines):
        extraction = extract_citizenship(lines, uuid4())
        extraction.document_type = "passport"
        extraction.common_fields.full_name.original_text = "Sample Person"
        extraction.common_fields.full_name.normalized_value = "Sample Person"
        extraction.common_fields.full_name.status = "found"
        return extraction

    monkeypatch.setattr(document_api, "extract_with_gemma", extract)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/documents/review",
                data={"consent": "true"},
                files={"file": ("sample.png", image, "image/png")},
            )
            document_id = created.json()["document_id"]
            returned_image = await client.get(f"/documents/{document_id}/image")
            listed = await client.get("/documents")
            loaded = await client.get(f"/documents/{document_id}")
            return created, returned_image, listed, loaded

    created, returned_image, listed, loaded = asyncio.run(workflow())
    assert created.status_code == 200
    assert created.json()["common_fields"]["full_name"]["original_text"] == "Sample Person"
    assert returned_image.content == image
    assert returned_image.headers["content-type"] == "image/png"
    assert listed.json()[0]["has_image"] == 1
    assert loaded.json()["raw_ocr_text"][0]["text"] == "Passport number P123"


def test_review_uses_configured_gemini_provider_and_requires_consent(tmp_path, monkeypatch) -> None:
    store = SQLiteStore(tmp_path / "gemini-review.sqlite3")
    app = make_app(store)
    monkeypatch.setenv("EXTRACTION_PROVIDER", "gemini")
    image = b"synthetic-image-bytes"
    monkeypatch.setattr(document_api, "decode_image", lambda data, mime: object())
    monkeypatch.setattr(document_api, "extract_ocr_lines", lambda image: pytest.fail("Gemini path must not use local OCR"))
    expected = extract_citizenship([OCRLine(text="Name: Sample Person")], uuid4())
    called = []

    async def gemini_extract(image_bytes, mime_type):
        called.append((image_bytes, mime_type))
        return expected

    monkeypatch.setattr(document_api, "extract_with_gemini", gemini_extract)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            config = await client.get("/documents/config")
            missing_consent = await client.post(
                "/documents/review", files={"file": ("sample.png", image, "image/png")}
            )
            uploaded = await client.post(
                "/documents/review",
                data={"consent": "true"},
                files={"file": ("sample.png", image, "image/png")},
            )
            return config, missing_consent, uploaded

    config, missing_consent, uploaded = asyncio.run(workflow())
    assert config.json()["provider"] == "gemini"
    assert "document image is sent to Google Gemini" in config.json()["disclosure"]
    assert missing_consent.status_code == 400
    assert uploaded.status_code == 200
    assert called == [(image, "image/png")]


def test_grouped_field_review_and_document_approval_keep_source_text(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "group-review.sqlite3")
    document_id = uuid4()
    extraction = extract_citizenship([OCRLine(text="Name: Original Sample", confidence=0.9)], document_id)
    extraction.common_fields.full_name.original_text = "Original Sample"
    extraction.common_fields.full_name.source_text = "Original Sample"
    extraction.common_fields.full_name.normalized_value = "Original Sample"
    extraction.common_fields.full_name.status = "found"
    store.save_document(extraction)
    app = make_app(store)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            edited = await client.patch(
                f"/documents/{document_id}/fields/common_fields.full_name",
                json={"normalized_value": "Corrected Sample", "user_verified": True},
            )
            approved = await client.post(f"/documents/{document_id}/approve", json={})
            loaded = await client.get(f"/documents/{document_id}")
            return edited, approved, loaded

    edited, approved, loaded = asyncio.run(workflow())
    field = edited.json()["common_fields"]["full_name"]
    assert edited.status_code == 200
    assert field["original_text"] == "Original Sample"
    assert field["source_text"] == "Original Sample"
    assert field["normalized_value"] == "Corrected Sample"
    assert field["user_verified"] is True
    assert field["user_corrected"] is True
    assert approved.status_code == 200
    assert approved.json()["approved"] is True
    assert loaded.json()["common_fields"]["full_name"]["original_text"] == "Original Sample"
    assert store.list_documents()[0]["approved_at"] is not None
    assert store.get_profile().fields["common_fields.full_name"].normalized_value == "Corrected Sample"


def test_profile_conflicts_require_explicit_replacement(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "conflict.sqlite3")
    first_id, second_id = uuid4(), uuid4()
    first = extract_citizenship(["Name: First Person"], first_id)
    first.fields.full_name_en.normalized_value = "First Person"
    first.fields.full_name_en.status = "found"
    first.fields.full_name_en.user_verified = True
    second = extract_citizenship(["Name: Second Person"], second_id)
    second.fields.full_name_en.normalized_value = "Second Person"
    second.fields.full_name_en.status = "found"
    second.fields.full_name_en.user_verified = True
    store.save_document(first)
    store.save_document(second)

    store.confirm_profile([first_id])
    app = make_app(store)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            blocked = await client.post(f"/documents/{second_id}/approve", json={})
            before_replace = await client.get("/profile")
            allowed = await client.post(
                f"/documents/{second_id}/approve", json={"replace_existing": ["full_name_en"]}
            )
            return blocked, before_replace, allowed

    blocked, before_replace, allowed = asyncio.run(workflow())
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["field_key"] == "full_name_en"
    assert before_replace.json()["fields"]["full_name_en"]["normalized_value"] == "First Person"
    assert allowed.status_code == 200
    assert store.get_profile().fields["full_name_en"].normalized_value == "Second Person"


def test_profile_field_update_requires_document_provenance_and_verification(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "profile-edit.sqlite3")
    document_id = uuid4()
    extraction = extract_citizenship(["Name: Original Person"], document_id)
    extraction.fields.full_name_en.normalized_value = "Original Person"
    extraction.fields.full_name_en.status = "found"
    store.save_document(extraction)
    app = make_app(store)

    async def workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            update = await client.patch(
                "/profile/fields/full_name_en",
                json={
                    "document_id": str(document_id),
                    "source_field_key": "full_name_en",
                    "normalized_value": "Reviewed Person",
                    "replace_existing": False,
                },
            )
            return update

    updated = asyncio.run(workflow())
    field = updated.json()["fields"]["full_name_en"]
    assert updated.status_code == 200
    assert field["normalized_value"] == "Reviewed Person"
    assert field["user_verified"] is True
    assert field["original_text"] == "Name: Original Person"
    assert field["source"]["document_id"] == str(document_id)
