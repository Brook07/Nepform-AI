"""Form metadata API tests; values are never part of the request schema."""

import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.forms import router


def test_analyze_accepts_only_control_metadata_and_counts_skips() -> None:
    app = FastAPI()
    app.include_router(router)

    async def send_metadata():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(
                "/forms/analyze",
                json={
                    "fields": [
                        {
                            "field_id": "field-1",
                            "control_type": "input",
                            "label": "पूरा नाम / Full Name",
                            "name": "full_name",
                            "id": "full-name",
                            "placeholder": "नाम लेख्नुहोस्",
                            "autocomplete": "name",
                            "input_type": "text",
                            "required": True,
                        }
                    ],
                    "skipped": [
                        {"control_type": "input", "reason": "sensitive"},
                        {"control_type": "input", "reason": "unsupported"},
                    ],
                },
            )

    response = asyncio.run(send_metadata())
    assert response.status_code == 200
    assert response.json()["fields"][0]["label"] == "पूरा नाम / Full Name"
    assert response.json()["skipped_count"] == 2
    assert response.json()["skipped_sensitive"] == 1
    assert response.json()["skipped_unsupported"] == 1


def test_form_metadata_rejects_field_values() -> None:
    app = FastAPI()
    app.include_router(router)

    async def send_value():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(
                "/forms/analyze",
                json={"fields": [{"field_id": "f1", "control_type": "input", "value": "not-collected"}]},
            )

    response = asyncio.run(send_value())
    assert response.status_code == 422
