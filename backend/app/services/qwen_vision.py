"""Local LM Studio vision OCR through its OpenAI-compatible API."""

from __future__ import annotations

import base64
import json
import logging
import os
from pathlib import Path

import cv2
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from dotenv import load_dotenv
from pydantic import ValidationError

from app.services.image_processing import decode_image
from app.schemas.documents import DocumentExtraction, OCRLine
from app.services.document_extraction import DocumentExtractionError, build_extraction
from app.services.document_schemas import DOCUMENT_INSTRUCTIONS, DOCUMENT_MODELS, classify_document_from_text

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_REPOSITORY_ROOT / ".env")

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://localhost:1234/v1"
DEFAULT_MODEL = "lmstudio-community/qwen2.5-vl-3b-instruct"
MAX_IMAGE_SIDE = 1280
JPEG_QUALITY = 85
REQUEST_TIMEOUT_SECONDS = 180


class QwenVisionError(RuntimeError):
    """Safe-to-display local model configuration or processing failure."""


_EMPTY_VALUES = {"", "n/a", "na", "none", "null", "missing", "not available", "not found", "not mentioned"}


def _normalise_candidate_value(value: object) -> dict[str, object]:
    """Adapt Qwen's compact string candidates to the validated field schema."""
    if isinstance(value, dict):
        result = dict(value)
        if "original_text" not in result and isinstance(result.get("value"), str):
            result["original_text"] = result["value"]
        result.setdefault("status", "found" if result.get("original_text") else "missing")
        result.setdefault("alternatives", [])
        return result
    if isinstance(value, str):
        if value.strip().casefold() in _EMPTY_VALUES:
            return {"original_text": None, "status": "missing", "alternatives": []}
        return {"original_text": value.strip(), "status": "found", "alternatives": []}
    if value is None:
        return {"original_text": None, "status": "missing", "alternatives": []}
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        text = str(value)
        return {"original_text": text, "status": "found", "alternatives": []}
    return {"original_text": None, "status": "unreadable", "alternatives": []}


def _normalise_field_group(raw: object, allowed_keys: set[str]) -> dict[str, dict[str, object]]:
    """Accept object or key/value-list output while retaining only known fields."""
    entries: list[tuple[object, object]]
    if isinstance(raw, dict):
        entries = list(raw.items())
    elif isinstance(raw, list):
        entries = [
            (item.get("key", item.get("field_name", item.get("name"))), item.get("value", item))
            for item in raw if isinstance(item, dict)
        ]
    else:
        return {}
    result = {}
    for key, value in entries:
        if isinstance(key, str) and key in allowed_keys:
            result[key] = _normalise_candidate_value(value)
    return result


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


async def _vision_json(image_bytes: bytes, mime_type: str, prompt: str) -> dict:
    """Request and validate JSON text from the local vision server.

    Qwen2.5-VL-3B does not reliably support LM Studio constrained JSON mode, so
    request JSON in the prompt and validate the returned object locally.
    """
    image_url = _prepare_image_url(image_bytes, mime_type)
    base_url, model = local_llm_base_url(), qwen_model_name()
    client = AsyncOpenAI(api_key="lm-studio", base_url=base_url, timeout=REQUEST_TIMEOUT_SECONDS)
    try:
        response = await client.chat.completions.create(
            model=model, temperature=0,
            messages=[
                {"role": "system", "content": "You inspect Nepali identity-document images. Return only valid JSON. Use only visible evidence. Never invent, infer, complete, translate, or silently normalize identity values."},
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ]},
            ],
        )
    except APITimeoutError as exc:
        raise QwenVisionError("Local LM Studio vision request timed out.") from exc
    except APIConnectionError as exc:
        raise QwenVisionError(f"Cannot connect to LM Studio at {base_url}. Start its Local Server and retry.") from exc
    except APIStatusError as exc:
        if exc.status_code == 404:
            raise QwenVisionError(f"LM Studio could not find model '{model}'. Load it in the Local Server and retry.") from exc
        detail = ""
        try:
            body = exc.response.json()
            error = body.get("error", body) if isinstance(body, dict) else {}
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("detail") or "")
        except (AttributeError, ValueError, TypeError):
            pass
        detail = " ".join(detail.split())[:240]
        suffix = f" {detail}" if detail else ""
        raise QwenVisionError(f"LM Studio rejected the vision request (HTTP {exc.status_code}).{suffix}") from exc
    finally:
        await client.close()
    content = response.choices[0].message.content if response.choices else None
    if not isinstance(content, str):
        raise QwenVisionError("The local vision model returned no JSON response.")
    try:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            value = json.loads(cleaned)
        except json.JSONDecodeError:
            start, end = cleaned.find("{"), cleaned.rfind("}")
            if start < 0 or end <= start:
                raise
            value = json.loads(cleaned[start : end + 1])
    except (json.JSONDecodeError, TypeError) as exc:
        raise QwenVisionError("The local vision model returned invalid JSON.") from exc
    if not isinstance(value, dict):
        raise QwenVisionError("The local vision model response must be a JSON object.")
    return value


async def refine_ocr_lines(image_bytes: bytes, mime_type: str, raw_lines: list[OCRLine]) -> list[OCRLine]:
    """Compare Tesseract lines to the image; keep unmatched or unsafe output unchanged."""
    source = [{"line_index": i, "text": line.text} for i, line in enumerate(raw_lines)]
    try:
        result = await _vision_json(image_bytes, mime_type, """Compare the supplied initial OCR lines with the visible document image.
Correct a line only where the image clearly supports the correction. Preserve Devanagari, spelling, dates and digits exactly as printed. Do not fill missing text. Return JSON: {"lines":[{"text":"visible line","source_line_indices":[0],"correction_reason":"short evidence-based reason or empty"}]}.
Keep reading order. Every output line must refer to one or more source_line_indices. Do not add a line without a source line. Initial OCR lines:\n""" + json.dumps(source, ensure_ascii=False))
        entries = result.get("lines")
        if not isinstance(entries, list):
            return raw_lines
        refined: list[OCRLine] = []
        for item in entries:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                continue
            indices = item.get("source_line_indices")
            if not isinstance(indices, list):
                continue
            valid = sorted({i for i in indices if isinstance(i, int) and 0 <= i < len(raw_lines)})
            if not valid:
                continue
            text = item["text"].strip()
            if not text:
                continue
            original = " ".join(raw_lines[i].text for i in valid)
            reason = item.get("correction_reason")
            changed = text != original
            # Avoid silently accepting a model rewrite with no stated visual basis.
            if changed and not (isinstance(reason, str) and reason.strip()):
                text = original
            source_line = raw_lines[valid[0]]
            refined.append(OCRLine(text=text, confidence=min((raw_lines[i].confidence for i in valid if raw_lines[i].confidence is not None), default=None), bounding_box=source_line.bounding_box, low_confidence=any(raw_lines[i].low_confidence for i in valid), source_line_indices=valid))
        return refined or raw_lines
    except QwenVisionError:
        # Preserve usable OCR if refinement itself fails; downstream extraction remains grounded.
        return raw_lines


async def extract_document_with_qwen(
    image_bytes: bytes,
    mime_type: str,
    raw_lines: list[OCRLine],
    selected_document_type: str | None = None,
) -> DocumentExtraction:
    """Refine OCR and extract supported document fields using local Qwen only."""
    if not raw_lines:
        raise QwenVisionError("OCR returned no text to extract.")
    refined = await refine_ocr_lines(image_bytes, mime_type, raw_lines)
    ocr_text = "\n".join(line.text for line in refined)
    document_type = selected_document_type or classify_document_from_text(ocr_text)
    if document_type is None:
        classification = await _vision_json(image_bytes, mime_type, "Classify visible Nepal document text as citizenship, passport, driving_license, national_identity_card, or other. Return JSON {\"document_type\":\"...\"}. Do not infer from dimensions.")
        document_type = classification.get("document_type")
    if document_type not in DOCUMENT_MODELS:
        raise QwenVisionError("Could not identify a supported document type from visible labels and text.")
    fields = list(DOCUMENT_MODELS[document_type].model_fields)
    if document_type == "citizenship":
        from app.schemas.documents import LegacyDocumentFields
        fields = list(dict.fromkeys([*fields, *LegacyDocumentFields.model_fields]))
    prompt = f"""Extract a Nepalese {document_type}. {DOCUMENT_INSTRUCTIONS[document_type]}
The image is authoritative; OCR text is a locator and comparison aid. Only return a value when visible in the image and supported by OCR. Never invent or complete missing values. Preserve Nepali and English names/scripts and exact printed dates/numbers. Keep BS and AD distinct; do not convert. Use missing/null when absent and unreadable when visible but illegible. Each candidate has original_text, status, alternatives, confidence (uncalibrated model score), source_line_indices, source_evidence (short exact visible label/value text), and correction_reason (only if corrected against image). Keep confidence separate from source OCR confidence. Return document_type exactly {document_type}, common_fields, and fields per this schema. Do not mark any value verified. Required document field keys: {json.dumps(fields, ensure_ascii=False)}. Refined OCR in reading order:\n{ocr_text}\nOriginal OCR is retained separately by the application."""
    result = await _vision_json(image_bytes, mime_type, prompt)
    for wrapper_key in ("result", "extraction", "data"):
        wrapped = result.get(wrapper_key)
        if isinstance(wrapped, dict) and "document_type" in wrapped:
            result = wrapped
            break
    # The type was selected by the user or determined before this extraction call.
    # Keep that validated type even if Qwen echoes a differently worded label.
    result["document_type"] = document_type
    from app.schemas.documents import LegacyDocumentFields, CommonPersonalFields

    document_keys = set(DOCUMENT_MODELS[document_type].model_fields)
    if document_type == "citizenship":
        document_keys.update(LegacyDocumentFields.model_fields)
    common_keys = set(CommonPersonalFields.model_fields)
    raw_common = result.get("common_fields")
    raw_fields = result.get("fields", result.get("document_fields"))
    normalized_common = _normalise_field_group(raw_common, common_keys)
    normalized_fields = _normalise_field_group(raw_fields, document_keys)
    # Qwen occasionally puts document-specific fields in common_fields.
    # Route only recognized keys into their declared document schema.
    for key, value in _normalise_field_group(raw_common, document_keys).items():
        normalized_fields.setdefault(key, value)
    result["common_fields"] = normalized_common
    result["fields"] = normalized_fields
    try:
        extraction = build_extraction(result, document_type, refined, original_lines=raw_lines)
    except DocumentExtractionError as exc:
        raise QwenVisionError(f"Local model response is missing required structured objects: {exc}") from exc
    except ValidationError as exc:
        locations = sorted({".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()})
        summary = ", ".join(location for location in locations if location)[:180]
        suffix = f" Invalid field metadata: {summary}." if summary else ""
        raise QwenVisionError(f"Local model response failed field validation.{suffix}") from exc
    except (TypeError, ValueError) as exc:
        raise QwenVisionError("Local model response contains incorrectly typed structured fields.") from exc
    # Retain raw engine output and Qwen's corrected reading as separate data.
    extraction.raw_ocr_text = raw_lines
    extraction.refined_ocr_text = refined
    return extraction
