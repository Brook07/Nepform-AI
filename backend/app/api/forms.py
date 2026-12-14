"""Metadata-only endpoint used by the user-triggered extension inspector."""

import os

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
        dictionary_match(
            field.label, field.name, field.element_id,
            " ".join((field.context, field.form_context)), field.aria_label,
        ) is None
        and len(normalize_label(" ".join((field.label, field.aria_label, field.name, field.element_id, field.placeholder, field.context, field.form_context))).replace(" ", "")) >= 5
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
    try:
        threshold = float(os.environ.get("NEPFORM_MATCH_MEDIUM_THRESHOLD", "0.72"))
        high_threshold = float(os.environ.get("NEPFORM_MATCH_HIGH_THRESHOLD", "0.90"))
        low_threshold = float(os.environ.get("NEPFORM_MATCH_LOW_THRESHOLD", "0.55"))
        margin = float(os.environ.get("NEPFORM_MATCH_AMBIGUITY_MARGIN", "0.08"))
        if not all(0 <= score <= 1 for score in (threshold, high_threshold, low_threshold, margin)):
            raise ValueError
        if not low_threshold <= threshold <= high_threshold:
            raise ValueError
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Form matching thresholds must be numeric, between 0 and 1, and ordered low <= medium <= high.") from exc
    return FormMatchResponse(
        matches=match_fields(
            request.fields, profile.fields, model,
            threshold=threshold, margin=margin,
            high_threshold=high_threshold, low_threshold=low_threshold,
        ),
        skipped_count=len(request.skipped),
        model_name=model.model_name if model else None,
    )
