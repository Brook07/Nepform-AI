"""Endpoints for document OCR."""

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.core.database import SQLiteStore
from app.schemas.citizenship import CitizenshipExtraction, CommonPersonalFields, CitizenshipDocumentFields, ExtractedDateField, FieldProvenance, FieldStatus
from app.schemas.profile import FieldReviewRequest, is_canonical_field
from app.services.extraction import extract_citizenship
from app.services.gemini_extraction import GeminiExtractionError, extract_with_gemini
from app.services.image_processing import ImageValidationError, decode_image, preprocess_for_ocr
from app.services.ocr import OCRDependencyError, OCRProcessingError, extract_ocr_lines

router = APIRouter(prefix="/documents", tags=["documents"])


async def get_store() -> SQLiteStore:
    return SQLiteStore()


@router.post("/upload")
async def upload_citizenship_document(
    file: UploadFile = File(...), store: SQLiteStore = Depends(get_store)
) -> CitizenshipExtraction:
    """Validate, OCR, structure and persist a citizenship image result."""
    try:
        image_bytes = await file.read(10 * 1024 * 1024 + 1)
        processed_image = preprocess_for_ocr(image_bytes, file.content_type)
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await file.close()

    try:
        lines = extract_ocr_lines(processed_image)
    except OCRDependencyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OCRProcessingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="OCR processing failed") from exc

    extraction = extract_citizenship(lines, uuid4())
    legacy = extraction.fields
    birth_date = legacy.date_of_birth_bs if legacy.date_of_birth_bs.normalized_value else legacy.date_of_birth_ad
    birth_calendar = "BS" if legacy.date_of_birth_bs.normalized_value else "AD"
    date_fields = {"date_of_birth_bs", "date_of_birth_ad", "issue_date_bs", "issue_date_ad"}
    document_fields = {}
    for key in CitizenshipDocumentFields.model_fields:
        if not hasattr(legacy, key):
            continue
        value = getattr(legacy, key)
        if key in date_fields:
            value = ExtractedDateField(
                **value.model_dump(),
                calendar="BS" if key.endswith("_bs") else "AD",
            )
        document_fields[key] = value
    extraction.common_fields = CommonPersonalFields(
        full_name=legacy.full_name_ne if legacy.full_name_ne.normalized_value else legacy.full_name_en,
        date_of_birth=ExtractedDateField(
            **birth_date.model_dump(), calendar=birth_calendar if birth_date.normalized_value else None,
        ),
        gender=legacy.gender,
        address=legacy.permanent_address,
        document_number=legacy.citizenship_number,
    )
    extraction.document_fields = document_fields
    store.save_document(extraction)
    return extraction


@router.post("/extract")
async def extract_document_with_gemini(file: UploadFile = File(...)) -> CitizenshipExtraction:
    """Validate an image and extract reviewable citizenship candidates with Gemini."""
    try:
        image_bytes = await file.read(10 * 1024 * 1024 + 1)
        # Reuse the existing signature, decoding, and dimension limits before forwarding.
        decode_image(image_bytes, file.content_type)
        extraction = await extract_with_gemini(image_bytes, file.content_type or "")
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GeminiExtractionError as exc:
        status_code = 503 if "not configured" in str(exc) else 502
        if "quota" in str(exc) or "rate limit" in str(exc):
            status_code = 429
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    finally:
        await file.close()
    return extraction


@router.get("")
async def list_documents(store: SQLiteStore = Depends(get_store)) -> list[dict[str, str]]:
    return store.list_documents()


@router.get("/{document_id}")
async def get_document(document_id: UUID, store: SQLiteStore = Depends(get_store)) -> CitizenshipExtraction:
    extraction = store.get_document(document_id)
    if extraction is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return extraction


@router.patch("/{document_id}/fields/{field_key}")
async def review_document_field(
    document_id: UUID,
    field_key: str,
    review: FieldReviewRequest,
    store: SQLiteStore = Depends(get_store),
) -> CitizenshipExtraction:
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
            raise HTTPException(status_code=404, detail="Unknown citizenship field")
        field = getattr(extraction.fields, field_key)
    if review.normalized_value is not None:
        value = review.normalized_value.strip()
        if not value and review.user_verified:
            raise HTTPException(status_code=422, detail="A confirmed field needs a value")
        if review.status not in {None, FieldStatus.FOUND} and value:
            raise HTTPException(status_code=422, detail="A value cannot have a missing or unavailable status")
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
