"""Consent-gated, non-persistent OCR refinement playground."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.image_processing import ImageValidationError, MAX_UPLOAD_BYTES, preprocess_document_for_ocr
from app.services.ocr import OCRDependencyError, OCRProcessingError, extract_ocr_lines
from app.services.qwen_vision import (
    QwenVisionError,
    extract_document_with_qwen,
    is_qwen_configured,
    local_llm_base_url,
    qwen_model_name,
)

router = APIRouter(prefix="/ocr", tags=["ocr-playground"])


@router.post("/extract")
async def extract_image_text(
    file: UploadFile = File(...),
    consent: bool = Form(False),
) -> dict[str, object]:
    """Run local OCR, Qwen image-assisted refinement and structured extraction without persistence."""
    if not consent:
        await file.close()
        raise HTTPException(status_code=400, detail="Consent is required before processing the image with local LM Studio.")
    try:
        image_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(image_bytes) > MAX_UPLOAD_BYTES:
            raise ImageValidationError("Image exceeds the 10 MB upload limit")
        processed, vision_image, vision_mime = preprocess_document_for_ocr(image_bytes, file.content_type)
        initial_lines = extract_ocr_lines(processed)
        extraction = await extract_document_with_qwen(vision_image, vision_mime, initial_lines)
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OCRDependencyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OCRProcessingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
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

    refined_lines = extraction.refined_ocr_text
    document_fields = {key: value.model_dump(mode="json") for key, value in extraction.document_fields.items()}
    common_fields = extraction.common_fields.model_dump(mode="json")
    return {
        # Keep legacy playground keys; extracted_text/lines now represent refined OCR.
        "extracted_text": "\n".join(line.text for line in refined_lines),
        "lines": [line.model_dump(mode="json") for line in refined_lines],
        "line_count": len(refined_lines),
        "confidence_available": any(line.confidence is not None for line in refined_lines),
        "bounding_boxes_available": any(line.bounding_box for line in refined_lines),
        "raw_ocr_text": [line.model_dump(mode="json") for line in extraction.raw_ocr_text],
        "refined_ocr_text": [line.model_dump(mode="json") for line in refined_lines],
        "document_type": extraction.document_type,
        "structured_fields": {"common_fields": common_fields, "document_fields": document_fields},
        "review_required": extraction.review_required,
        "review_reasons": extraction.review_reasons,
        "warnings": extraction.warnings,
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
            "After you consent, the image is processed by local Tesseract and the configured Qwen vision model through your local LM Studio server for OCR refinement and field extraction. "
            "The image is not sent to a cloud provider or saved by this playground. Start LM Studio and load the configured model before extracting text."
        ),
    }
