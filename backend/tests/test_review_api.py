"""Document review and profile API workflow tests using temporary SQLite."""

import asyncio
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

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
