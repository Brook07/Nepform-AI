"""Local LM Studio vision OCR tests with the OpenAI SDK mocked."""

import asyncio
import base64
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from app.services import qwen_vision


def png_bytes(width=1800, height=900):
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    return encoded.tobytes()


def install_client_mock(monkeypatch, content="नाम\nEnglish line", error=None):
    captured = {}

    class MockCompletions:
        async def create(self, **kwargs):
            captured["request"] = kwargs
            if error:
                raise error
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    class MockClient:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.chat = SimpleNamespace(completions=MockCompletions())

        async def close(self):
            captured["closed"] = True

    monkeypatch.setattr(qwen_vision, "AsyncOpenAI", MockClient)
    return captured


def test_sends_resized_jpeg_to_local_lm_studio(monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://localhost:1234/v1")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen2.5-vl-3b-instruct")
    captured = install_client_mock(monkeypatch)

    result = asyncio.run(qwen_vision.transcribe_document_image(png_bytes(), "image/png"))

    request = captured["request"]
    assert result == ["नाम", "English line"]
    assert captured["client"] == {
        "api_key": "lm-studio",
        "base_url": "http://localhost:1234/v1",
        "timeout": qwen_vision.REQUEST_TIMEOUT_SECONDS,
    }
    assert request["model"] == "qwen2.5-vl-3b-instruct"
    assert request["temperature"] == 0
    messages = request["messages"]
    assert messages[0]["role"] == "system"
    user_content = messages[1]["content"]
    assert "Return only the extracted text" in user_content[0]["text"]
    image_url = user_content[1]["image_url"]["url"]
    assert image_url.startswith("data:image/jpeg;base64,")
    jpeg = base64.b64decode(image_url.partition(",")[2])
    decoded = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert max(decoded.shape[:2]) == 1280
    assert captured["closed"] is True


def test_uses_config_defaults(monkeypatch):
    monkeypatch.delenv("LOCAL_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LOCAL_LLM_MODEL", raising=False)
    assert qwen_vision.local_llm_base_url() == "http://localhost:1234/v1"
    assert qwen_vision.qwen_model_name() == "qwen2.5-vl-3b-instruct"


def test_maps_connection_failure_to_lm_studio_start_reminder(monkeypatch):
    class FakeConnectionError(Exception):
        pass

    install_client_mock(monkeypatch, error=FakeConnectionError())
    monkeypatch.setattr(qwen_vision, "APIConnectionError", FakeConnectionError)
    with pytest.raises(qwen_vision.QwenVisionError, match="Start the Local Server in the LM Studio app"):
        asyncio.run(qwen_vision.transcribe_document_image(png_bytes(), "image/png"))


def test_maps_missing_model_error(monkeypatch):
    class FakeStatusError(Exception):
        status_code = 404

    install_client_mock(monkeypatch, error=FakeStatusError())
    monkeypatch.setattr(qwen_vision, "APIStatusError", FakeStatusError)
    with pytest.raises(qwen_vision.QwenVisionError, match="Load that model in LM Studio"):
        asyncio.run(qwen_vision.transcribe_document_image(png_bytes(), "image/png"))


def test_rejects_empty_model_response(monkeypatch):
    install_client_mock(monkeypatch, content="")
    with pytest.raises(qwen_vision.QwenVisionError, match="empty or unreadable"):
        asyncio.run(qwen_vision.transcribe_document_image(png_bytes(), "image/png"))
