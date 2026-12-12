"""Synthetic API workflow test; OCR is stubbed here, separate OCR eval is real."""

import asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import app.api.documents as documents_api
import app.api.forms as forms_api
import app.api.profile as profile_api
from app.core.database import SQLiteStore
from app.schemas.citizenship import OCRLine


def test_upload_review_confirm_match_delete_workflow(tmp_path, monkeypatch):
    store = SQLiteStore(tmp_path / "workflow.sqlite3")
    app = FastAPI()
    app.include_router(documents_api.router)
    app.include_router(profile_api.router)
    app.include_router(forms_api.router)

    async def provide_store():
        return store

    app.dependency_overrides[documents_api.get_store] = provide_store
    app.dependency_overrides[profile_api.get_store] = provide_store
    monkeypatch.setattr(forms_api, "SQLiteStore", lambda: store)
    monkeypatch.setattr(
        documents_api,
        "extract_ocr_lines",
        lambda image: [OCRLine(text="Full Name: Sample Citizen", confidence=0.98)],
    )

    # The upload handler validates image bytes before it reaches stubbed OCR.
    # Use a generated valid PNG rather than a persisted private document.
    import cv2
    import numpy as np
    ok, encoded = cv2.imencode(".png", np.full((80, 240, 3), 255, dtype=np.uint8))
    assert ok

    async def full_workflow():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            uploaded = await client.post(
                "/documents/upload",
                files={"file": ("synthetic.png", encoded.tobytes(), "image/png")},
            )
            document_id = uploaded.json()["document_id"]
            reviewed = await client.patch(
                f"/documents/{document_id}/fields/full_name_en",
                json={"normalized_value": "Reviewed Sample Citizen", "user_verified": True},
            )
            confirmed = await client.post("/profile/confirm", json={"document_ids": [document_id]})
            matched = await client.post("/forms/match", json={"fields": [{
                "field_id": "name-1", "control_type": "input", "label": "Full Name",
            }]})
            deleted = await client.delete("/profile")
            return uploaded, reviewed, confirmed, matched, deleted

    uploaded, reviewed, confirmed, matched, deleted = asyncio.run(full_workflow())
    assert uploaded.status_code == 200
    assert reviewed.json()["raw_ocr_text"][0]["text"] == "Full Name: Sample Citizen"
    assert reviewed.json()["fields"]["full_name_en"]["normalized_value"] == "Reviewed Sample Citizen"
    assert confirmed.status_code == 200
    assert matched.json()["matches"][0]["suggested_value"] == "Reviewed Sample Citizen"
    assert matched.json()["matches"][0]["eligible_for_review"] is True
    assert deleted.status_code == 204
