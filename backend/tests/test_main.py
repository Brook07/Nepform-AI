"""Tests for the backend's public health endpoint."""

import asyncio

from httpx import ASGITransport, AsyncClient
from app.main import app



def test_health_returns_running_status() -> None:
    async def make_request() -> tuple[int, dict[str, str]]:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")
            return response.status_code, response.json()

    status_code, body = asyncio.run(make_request())

    assert status_code == 200
    assert body == {
        "status": "ok",
        "service": "NepForm AI backend",
    }
