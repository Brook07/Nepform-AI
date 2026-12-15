"""Endpoints for document OCR."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError

from app.database import SQLiteStore
from app.schemas.documents import DocumentExtraction, CommonPersonalFields, FieldProvenance, FieldStatus, OCRLine
from app.schemas.profile import DocumentApprovalRequest, FieldReviewRequest, is_canonical_field
from app.services.qwen_vision import QwenVisionError, extract_document_with_qwen, local_llm_base_url, qwen_model_name
from app.services.image_processing import (
    ImageValidationError,
    preprocess_document_for_ocr,
)

router = APIRouter(prefix="/documents", tags=["documents"])


async def get_store() -> SQLiteStore:
    return SQLiteStore()


def parse_ocr_lines(serialized_lines: str) -> list[OCRLine]:
    """Validate OCR metadata submitted from the OCR-only first stage."""
    try:
        payload = json.loads(serialized_lines)
        if not isinstance(payload, list) or not payload or len(payload) > 500:
            raise ValueError("OCR text must contain between 1 and 500 lines")
        lines = [OCRLine.model_validate(item) for item in payload]
    except (json.JSONDecodeError, TypeError, ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid OCR line data: {exc}") from exc
    if sum(len(line.text) for line in lines) > 100_000:
        raise HTTPException(status_code=422, detail="OCR text is larger than the supported limit")
    return lines


@router.post("/review")
async def create_document_review(
    file: UploadFile = File(...),
    consent: bool = Form(False),
    document_type: str = Form("auto"),
    raw_ocr_text: str = Form(..., max_length=200_000),
    store: SQLiteStore = Depends(get_store),
) -> DocumentExtraction:
    """Run only Qwen refinement/extraction over OCR supplied by the first stage."""
    if not consent:
        await file.close()
        raise HTTPException(status_code=400, detail="Consent is required before local document processing.")
    if document_type not in {"auto", "citizenship", "passport", "driving_license", "national_identity_card"}:
        await file.close()
        raise HTTPException(status_code=422, detail="Unsupported document type")
    try:
        lines = parse_ocr_lines(raw_ocr_text)
    except HTTPException:
        await file.close()
        raise

    try:
        image_bytes = await file.read(10 * 1024 * 1024 + 1)
        _, vision_image, vision_mime = preprocess_document_for_ocr(image_bytes, file.content_type)
        selected_type = None if document_type == "auto" else document_type
        extraction = await extract_document_with_qwen(
            vision_image, vision_mime, lines, selected_document_type=selected_type
        )
        store.save_document(extraction, image_data=image_bytes, image_mime=file.content_type)
        return extraction
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except QwenVisionError as exc:
        message = str(exc).lower()
        status_code = 504 if "timed out" in message else 503 if "connect" in message or "could not find model" in message else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    finally:
        await file.close()


# Keep the earlier upload URL as an alias to the shared, consent-gated pipeline.
router.add_api_route(
    "/upload",
    create_document_review,
    methods=["POST"],
    response_model=DocumentExtraction,
    name="upload_document",
)


@router.get("/config")
async def extraction_config() -> dict[str, str]:
    """Return local provider disclosure safe for the review UI."""
    return {"provider": "qwen_local", "model": qwen_model_name(), "base_url": local_llm_base_url(), "disclosure": "The image and OCR text are processed by the configured Qwen vision model through your local LM Studio server. No cloud inference is used. The image and extraction are retained locally until deleted."}


@router.post("/extract")
async def extract_document(
    file: UploadFile = File(...),
    consent: bool = Form(False),
    document_type: str = Form("auto"),
    raw_ocr_text: str = Form(..., max_length=200_000),
) -> DocumentExtraction:
    """Run only stage-two AI extraction without persisting a review record."""
    if not consent:
        await file.close()
        raise HTTPException(status_code=400, detail="Consent is required before local document processing.")
    if document_type not in {"auto", "citizenship", "passport", "driving_license", "national_identity_card"}:
        await file.close()
        raise HTTPException(status_code=422, detail="Unsupported document type")
    try:
        lines = parse_ocr_lines(raw_ocr_text)
    except HTTPException:
        await file.close()
        raise
    try:
        image_bytes = await file.read(10 * 1024 * 1024 + 1)
        _, vision_image, vision_mime = preprocess_document_for_ocr(image_bytes, file.content_type)
        selected_type = None if document_type == "auto" else document_type
        extraction = await extract_document_with_qwen(
            vision_image, vision_mime, lines, selected_document_type=selected_type
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except QwenVisionError as exc:
        message = str(exc).lower()
        status_code = 504 if "timed out" in message else 503 if "connect" in message or "could not find model" in message else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    finally:
        await file.close()
    return extraction


@router.get("")
async def list_documents(store: SQLiteStore = Depends(get_store)) -> list[dict[str, object]]:
    return store.list_documents()


@router.get("/{document_id}")
async def get_document(document_id: UUID, store: SQLiteStore = Depends(get_store)) -> DocumentExtraction:
    extraction = store.get_document(document_id)
    if extraction is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return extraction


@router.get("/{document_id}/image")
async def get_document_image(document_id: UUID, store: SQLiteStore = Depends(get_store)) -> Response:
    image = store.get_document_image(document_id)
    if image is None:
        if store.get_document(document_id) is None:
            raise HTTPException(status_code=404, detail="Document not found")
        raise HTTPException(status_code=404, detail="No retained source image for this document")
    image_bytes, mime_type = image
    return Response(content=image_bytes, media_type=mime_type, headers={"Cache-Control": "no-store"})


@router.post("/{document_id}/approve")
async def approve_document(
    document_id: UUID,
    request: DocumentApprovalRequest,
    store: SQLiteStore = Depends(get_store),
) -> dict[str, object]:
    try:
        profile = store.approve_document(document_id, request.replace_existing)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc
    except ValueError as exc:
        if hasattr(exc, "field_key"):
            raise HTTPException(
                status_code=409,
                detail={"message": "A profile value already exists with different verified information.", "field_key": exc.field_key},
            ) from exc
        raise HTTPException(status_code=422, detail="Confirm at least one field before approving this document") from exc
    return {"approved": True, "profile": profile}


@router.patch("/{document_id}/fields/{field_key}")
async def review_document_field(
    document_id: UUID,
    field_key: str,
    review: FieldReviewRequest,
    store: SQLiteStore = Depends(get_store),
) -> DocumentExtraction:
    extraction = store.get_document(document_id)
    if extraction is None:
        raise HTTPException(status_code=404, detail="Document not found")

    if "." in field_key:
        group, key = field_key.split(".", 1)
        model = CommonPersonalFields if group == "common_fields" else None
        if group == "document_fields":
            if key not in extraction.document_fields:
                raise HTTPException(status_code=404, detail="Unknown document field")
            field = extraction.document_fields[key]
        elif model and key in model.model_fields:
            field = getattr(extraction.common_fields, key)
        else:
            raise HTTPException(status_code=404, detail="Unknown extraction field")
    else:
        if not is_canonical_field(field_key):
            raise HTTPException(status_code=404, detail="Unknown legacy document field")
        field = getattr(extraction.fields, field_key)
    if review.normalized_value is not None:
        value = review.normalized_value.strip()
        if not value and review.user_verified:
            raise HTTPException(status_code=422, detail="A confirmed field needs a value")
        if review.status not in {None, FieldStatus.FOUND} and value:
            raise HTTPException(status_code=422, detail="A value cannot have a missing or unavailable status")
        if value and value != field.normalized_value:
            field.user_corrected = True
        field.normalized_value = value or None
        field.status = review.status or (FieldStatus.FOUND if value else FieldStatus.MISSING)
        if value and (field.source is None or field.source.method != "user_review"):
            field.source = FieldProvenance(
                document_id=document_id,
                line_indices=field.source.line_indices if field.source else [],
                method="user_review",
            )
    elif review.status is not None:
        if review.status == FieldStatus.FOUND:
            raise HTTPException(status_code=422, detail="A found field needs a value")
        field.status = review.status
        field.normalized_value = None

    field.user_verified = review.user_verified
    if review.user_verified and field.status != "found":
        raise HTTPException(status_code=422, detail="Only a found value can be confirmed")
    store.update_document(extraction)
    return extraction


@router.delete("/{document_id}", status_code=204)
async def delete_document(document_id: UUID, store: SQLiteStore = Depends(get_store)) -> None:
    if not store.delete_document(document_id):
        raise HTTPException(status_code=404, detail="Document not found")
