"""OCR-only endpoints. AI refinement and extraction live in the documents route."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.image_processing import (
    ImageValidationError,
    MAX_UPLOAD_BYTES,
    preprocess_document_for_ocr,
)
from app.services.ocr import OCRDependencyError, OCRProcessingError, extract_ocr_lines
from app.services.qwen_vision import is_qwen_configured, local_llm_base_url, qwen_model_name

router = APIRouter(prefix="/ocr", tags=["ocr"])


@router.post("/process")
async def process_document_ocr(
    file: UploadFile = File(...),
    consent: bool = Form(False),
) -> dict[str, object]:
    """Return only the original OCR transcription and line metadata; call no AI model."""
    if not consent:
        await file.close()
        raise HTTPException(status_code=400, detail="Consent is required before local document processing.")
    try:
        source_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        processed_image, _, _ = preprocess_document_for_ocr(source_bytes, file.content_type)
        lines = extract_ocr_lines(processed_image)
        return {
            "raw_ocr_text": [line.model_dump(mode="json") for line in lines],
            "line_count": len(lines),
            "confidence_available": any(line.confidence is not None for line in lines),
            "bounding_boxes_available": any(line.bounding_box for line in lines),
        }
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OCRDependencyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OCRProcessingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        await file.close()


# Preserve the previous URL as an OCR-only alias. Qwen runs only in stage two.
router.add_api_route("/extract", process_document_ocr, methods=["POST"], name="ocr_only_alias")


@router.get("/config")
async def local_model_config() -> dict[str, object]:
    """Return non-secret local model settings and the data handling notice."""
    return {
        "configured": is_qwen_configured(),
        "provider": "LM Studio (local)",
        "base_url": local_llm_base_url(),
        "model": qwen_model_name(),
        "disclosure": (
            "OCR runs locally first. After you choose the Qwen step, the original document image and OCR text "
            "are sent to your local LM Studio server for refinement and structured extraction. Nothing is sent to a cloud AI service."
        ),
    }
