"""Minimal webpage form metadata accepted from the extension."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DetectedField(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    field_id: str = Field(min_length=1, max_length=80)
    control_type: Literal["input", "textarea", "select"]
    label: str = Field(default="", max_length=300)
    name: str = Field(default="", max_length=200)
    element_id: str = Field(default="", max_length=200, alias="id")
    placeholder: str = Field(default="", max_length=300)
    autocomplete: str = Field(default="", max_length=120)
    aria_label: str = Field(default="", max_length=300)
    context: str = Field(default="", max_length=300)
    form_context: str = Field(default="", max_length=300)
    input_type: str = Field(default="", max_length=40)
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=50)


class SkippedControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    control_type: str = Field(max_length=40)
    reason: Literal["sensitive", "unsupported"]


class FormAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[DetectedField] = Field(max_length=200)
    skipped: list[SkippedControl] = Field(default_factory=list, max_length=100)


class FormAnalyzeResponse(BaseModel):
    fields: list[DetectedField]
    skipped_count: int
    skipped_sensitive: int
    skipped_unsupported: int


class FormMatchRequest(FormAnalyzeRequest):
    """Current visible form metadata only; the profile is read server-side."""


class FieldMatch(BaseModel):
    field_id: str
    original_label: str
    suggested_profile_field: str | None = None
    suggested_value: str | None = None
    control_type: Literal["input", "textarea", "select"] = "input"
    input_type: str = ""
    semantic_category: str | None = None
    method: Literal["dictionary", "semantic", "none"]
    confidence: float = Field(ge=0, le=1)
    confidence_band: Literal["high", "medium", "low"] = "low"
    explanation: str
    compatibility: Literal["compatible", "incompatible", "unknown", "unmatched"]
    supported: bool = False
    has_profile_value: bool = False
    eligible_for_review: bool


class FormMatchResponse(BaseModel):
    matches: list[FieldMatch]
    skipped_count: int = 0
    model_name: str | None = None
