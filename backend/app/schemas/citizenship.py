"""Canonical, provenance-aware schema for citizenship OCR candidates."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FieldStatus(StrEnum):
    FOUND = "found"
    MISSING = "missing"
    UNREADABLE = "unreadable"
    NOT_APPLICABLE = "not_applicable"


class OCRLine(BaseModel):
    text: str
    confidence: float | None = Field(default=None, ge=0, le=1)


class FieldProvenance(BaseModel):
    document_id: UUID
    line_indices: list[int] = Field(default_factory=list)
    method: Literal["ocr", "gemini", "user_review"] = "ocr"


class ExtractedField(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    status: FieldStatus = FieldStatus.MISSING
    original_text: str | None = None
    normalized_value: str | None = None
    language: Literal["ne", "en", "mixed", "unknown"] | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: FieldProvenance | None = None
    alternatives: list[str] = Field(default_factory=list)
    user_verified: bool = False

    @model_validator(mode="after")
    def validate_value_state(self) -> "ExtractedField":
        if self.status in {FieldStatus.MISSING, FieldStatus.UNREADABLE, FieldStatus.NOT_APPLICABLE}:
            if self.normalized_value is not None:
                raise ValueError("Only found fields may have a normalized value")
        if self.status == FieldStatus.FOUND and not self.normalized_value:
            raise ValueError("Found fields require a normalized value")
        if self.user_verified and self.status != FieldStatus.FOUND:
            raise ValueError("Only found fields may be user verified")
        return self


class CitizenshipFields(BaseModel):
    full_name_ne: ExtractedField = Field(default_factory=ExtractedField)
    full_name_en: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth_bs: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth_ad: ExtractedField = Field(default_factory=ExtractedField)
    citizenship_number: ExtractedField = Field(default_factory=ExtractedField)
    national_id_number: ExtractedField = Field(default_factory=ExtractedField)
    gender: ExtractedField = Field(default_factory=ExtractedField)
    father_name: ExtractedField = Field(default_factory=ExtractedField)
    mother_name: ExtractedField = Field(default_factory=ExtractedField)
    permanent_address: ExtractedField = Field(default_factory=ExtractedField)
    district: ExtractedField = Field(default_factory=ExtractedField)
    municipality: ExtractedField = Field(default_factory=ExtractedField)
    ward_number: ExtractedField = Field(default_factory=ExtractedField)
    issuing_authority: ExtractedField = Field(default_factory=ExtractedField)
    issue_date_bs: ExtractedField = Field(default_factory=ExtractedField)
    issue_date_ad: ExtractedField = Field(default_factory=ExtractedField)


class CitizenshipExtraction(BaseModel):
    document_id: UUID
    document_type: Literal["citizenship", "national_identity_card", "other"] = "citizenship"
    raw_ocr_text: list[OCRLine]
    fields: CitizenshipFields
