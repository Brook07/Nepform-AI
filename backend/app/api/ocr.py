"""OCR-only tools that do not classify, extract, or persist uploaded documents."""

import unicodedata

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.schemas.citizenship import OCRLine
from app.services.image_processing import ImageValidationError, MAX_UPLOAD_BYTES, decode_image
from app.services.qwen_vision import (
    QwenVisionError,
    is_qwen_configured,
    local_llm_base_url,
    qwen_model_name,
    transcribe_document_image,
)

router = APIRouter(prefix="/ocr", tags=["ocr-playground"])


def _is_supported_ocr_character(character: str) -> bool:
    """Allow Nepali Devanagari, English Latin, numbers and punctuation/symbols."""
    codepoint = ord(character)
    category = unicodedata.category(character)
    if character.isspace() or category.startswith(("P", "S", "N")):
        return True
    if 0x0900 <= codepoint <= 0x097F or 0xA8E0 <= codepoint <= 0xA8FF or 0x1CD0 <= codepoint <= 0x1CFF:
        return category.startswith(("L", "M"))
    if codepoint <= 0x024F:
        return category.startswith(("L", "M"))
    return False


def _filter_supported_text(text: str) -> str:
    """Remove characters from scripts outside the playground's Nepali/English scope."""
    return "".join(character for character in text if _is_supported_ocr_character(character)).strip()


@router.post("/extract")
async def extract_image_text(
    file: UploadFile = File(...),
    consent: bool = Form(False),
) -> dict[str, object]:
    """Send a consented document image to Qwen vision without saving the upload."""
    if not consent:
        await file.close()
        raise HTTPException(status_code=400, detail="Consent is required before processing the image with local LM Studio.")
    try:
        image_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(image_bytes) > MAX_UPLOAD_BYTES:
            raise ImageValidationError("Image exceeds the 10 MB upload limit")
        decode_image(image_bytes, file.content_type)
        text_lines = await transcribe_document_image(image_bytes, file.content_type or "")
        lines = [
            OCRLine(text=filtered)
            for raw_line in text_lines
            if (filtered := _filter_supported_text(raw_line))
        ]
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except QwenVisionError as exc:
        message = str(exc)
        if "not configured" in message:
            status_code = 503
        elif "could not find model" in message.lower() or "cannot connect to lm studio" in message.lower():
            status_code = 503
        elif "timed out" in message:
            status_code = 504
        else:
            status_code = 502
        raise HTTPException(status_code=status_code, detail=message) from exc
    finally:
        await file.close()

    return {
        "extracted_text": "\n".join(line.text for line in lines),
        "lines": [line.model_dump() for line in lines],
        "line_count": len(lines),
        "confidence_available": False,
        "bounding_boxes_available": False,
    }


@router.get("/config")
async def qwen_playground_config() -> dict[str, object]:
    """Expose non-secret provider configuration and data handling for the UI."""
    return {
        "configured": is_qwen_configured(),
        "provider": "LM Studio (local)",
        "base_url": local_llm_base_url(),
        "model": qwen_model_name(),
        "disclosure": (
            "After you consent, the selected image is resized and processed by the configured Qwen vision model through your local LM Studio server. "
            "The image is not sent to a cloud provider or saved by this playground. Start the LM Studio Local Server and load the configured model before extracting text."
        ),
    }
