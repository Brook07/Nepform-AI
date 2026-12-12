"""Metadata-only endpoint used by the user-triggered extension inspector."""

from fastapi import APIRouter, HTTPException

from app.core.database import SQLiteStore
from app.schemas.forms import FormAnalyzeRequest, FormAnalyzeResponse, FormMatchRequest, FormMatchResponse
from app.services.form_matching import dictionary_match, match_fields, normalize_label
from app.services.semantic_matcher import get_semantic_model

router = APIRouter(prefix="/forms", tags=["forms"])


@router.post("/analyze", response_model=FormAnalyzeResponse)
async def analyze_form_metadata(request: FormAnalyzeRequest) -> FormAnalyzeResponse:
    """Validate and return allowed controls without storing page data."""
    sensitive = sum(item.reason == "sensitive" for item in request.skipped)
    unsupported = sum(item.reason == "unsupported" for item in request.skipped)
    return FormAnalyzeResponse(
        fields=request.fields,
        skipped_count=len(request.skipped),
        skipped_sensitive=sensitive,
        skipped_unsupported=unsupported,
    )


@router.post("/match", response_model=FormMatchResponse)
async def match_form_to_profile(request: FormMatchRequest) -> FormMatchResponse:
    """Match submitted control metadata against only the confirmed local profile."""
    profile = SQLiteStore().get_profile()
    needs_semantic = any(
        dictionary_match(field.label, field.name, field.element_id) is None
        and len(normalize_label(" ".join((field.label, field.name, field.element_id, field.placeholder))).replace(" ", "")) >= 5
        for field in request.fields
    )
    model = None
    if needs_semantic:
        try:
            model = get_semantic_model()
        except (RuntimeError, OSError) as exc:
            raise HTTPException(
                status_code=503,
                detail="Semantic matching model is unavailable. Install dependencies and download the configured model.",
            ) from exc
    return FormMatchResponse(
        matches=match_fields(request.fields, profile.fields, model),
        skipped_count=len(request.skipped),
        model_name=model.model_name if model else None,
    )
