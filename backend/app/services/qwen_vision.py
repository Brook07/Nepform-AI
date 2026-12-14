"""Local LM Studio vision OCR through its OpenAI-compatible API."""

from __future__ import annotations

import base64
import logging
import os

import cv2
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

from app.services.image_processing import decode_image

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://localhost:1234/v1"
DEFAULT_MODEL = "qwen2.5-vl-3b-instruct"
MAX_IMAGE_SIDE = 1280
JPEG_QUALITY = 85
REQUEST_TIMEOUT_SECONDS = 180


class QwenVisionError(RuntimeError):
    """Safe-to-display local model configuration or processing failure."""


def is_qwen_configured() -> bool:
    """The local OpenAI-compatible server needs no real API key."""
    return True


def local_llm_base_url() -> str:
    return os.environ.get("LOCAL_LLM_BASE_URL", DEFAULT_BASE_URL).strip().rstrip("/") or DEFAULT_BASE_URL


def qwen_model_name() -> str:
    return os.environ.get("LOCAL_LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


def _prepare_image_url(image_bytes: bytes, mime_type: str) -> str:
    """Resize the validated image and encode the OpenAI image data URL."""
    image = decode_image(image_bytes, mime_type)
    height, width = image.shape[:2]
    longest_side = max(height, width)
    if longest_side > MAX_IMAGE_SIDE:
        scale = MAX_IMAGE_SIDE / longest_side
        image = cv2.resize(
            image,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    success, encoded = cv2.imencode(
        ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
    )
    if not success:
        raise QwenVisionError("Could not prepare the image for local OCR. Try a JPEG or PNG image.")
    return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")


async def transcribe_document_image(image_bytes: bytes, mime_type: str = "image/jpeg") -> list[str]:
    """Transcribe a consented image locally through LM Studio."""
    image_url = _prepare_image_url(image_bytes, mime_type)

    base_url = local_llm_base_url()
    model = qwen_model_name()
    client = AsyncOpenAI(api_key="lm-studio", base_url=base_url, timeout=REQUEST_TIMEOUT_SECONDS)
    try:
        response = await client.chat.completions.create(
            model=model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an OCR transcription system. Accurately extract visible text in Nepali "
                        "(Devanagari) and English. Preserve the original reading order, line breaks, and "
                        "document structure. Do not translate, infer, summarize, or add commentary."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Transcribe all Nepali and English text visible in this image. "
                                "Preserve line breaks and structure. Return only the extracted text, "
                                "without explanation or extra commentary."
                            ),
                        },
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                },
            ],
        )
    except APITimeoutError as exc:
        raise QwenVisionError("LM Studio OCR timed out. Try a smaller or clearer image.") from exc
    except APIConnectionError as exc:
        logger.warning(
            "Could not connect to the local LM Studio server at %s. Start the Local Server in LM Studio and retry.",
            base_url,
        )
        raise QwenVisionError(
            f"Cannot connect to LM Studio at {base_url}. Start the Local Server in the LM Studio app, then retry."
        ) from exc
    except APIStatusError as exc:
        if exc.status_code == 404:
            raise QwenVisionError(
                f"LM Studio could not find model '{model}'. Load that model in LM Studio's Local Server and retry."
            ) from exc
        raise QwenVisionError(f"LM Studio rejected the OCR request (HTTP {exc.status_code}).") from exc
    finally:
        await client.close()

    content = response.choices[0].message.content if response.choices else None
    if not isinstance(content, str) or not content.strip():
        raise QwenVisionError("The local model returned an empty or unreadable OCR response.")

    lines = [line.strip() for line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return [line for line in lines if line]
