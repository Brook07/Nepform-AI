"""Canonical document extraction schemas for supported Nepali identity documents."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class FieldStatus(StrEnum):
    FOUND = "found"
    MISSING = "missing"
    UNREADABLE = "unreadable"
    NOT_APPLICABLE = "not_applicable"


class OCRLine(BaseModel):
    text: str
    confidence: float | None = Field(default=None, ge=0, le=1)
    bounding_box: list[tuple[float, float]] | None = None
    low_confidence: bool = False
    source_line_indices: list[int] = Field(default_factory=list, exclude=True)

    @model_validator(mode="after")
    def mark_low_confidence(self) -> "OCRLine":
        if self.confidence is not None and self.confidence < 0.65:
            self.low_confidence = True
        return self


class FieldProvenance(BaseModel):
    document_id: UUID
    line_indices: list[int] = Field(default_factory=list)
    method: str = "ocr"


class ExtractedField(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    status: FieldStatus = FieldStatus.MISSING
    field_name: str | None = None
    original_text: str | None = None
    original_ocr_text: str | None = None
    source_text: str | None = None
    normalized_value: str | None = None
    language: Literal["ne", "en", "mixed", "unknown"] | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    # Kept separate from model confidence: this is the originating OCR engine score.
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    source_evidence: list[str] = Field(default_factory=list)
    correction_reason: str | None = None
    bounding_box: list[tuple[float, float]] | None = None
    source: FieldProvenance | None = None
    alternatives: list[str] = Field(default_factory=list)
    user_verified: bool = False
    user_corrected: bool = False

    @model_validator(mode="after")
    def validate_value_state(self) -> "ExtractedField":
        if self.source_text is None and self.original_text is not None:
            self.source_text = self.original_text
        if self.status in {FieldStatus.MISSING, FieldStatus.UNREADABLE, FieldStatus.NOT_APPLICABLE}:
            if self.normalized_value is not None:
                raise ValueError("Only found fields may have a normalized value")
        if self.status == FieldStatus.FOUND and not self.normalized_value:
            raise ValueError("Found fields require a normalized value")
        if self.user_verified and self.status != FieldStatus.FOUND:
            raise ValueError("Only found fields may be user verified")
        return self

    @computed_field
    @property
    def value(self) -> str | None:
        """Convenient structured-output alias while preserving the legacy key."""
        return self.normalized_value


class ExtractedDateField(ExtractedField):
    """Date candidate retaining the printed form and calendar interpretation."""

    calendar: Literal["BS", "AD", "unknown"] | None = None
    normalized_date: str | None = None


class CommonPersonalFields(BaseModel):
    """Universal personal values shared by supported Nepali document types."""

    full_name: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth: ExtractedDateField = Field(default_factory=ExtractedDateField)
    gender: ExtractedField = Field(default_factory=ExtractedField)
    address: ExtractedField = Field(default_factory=ExtractedField)
    nationality: ExtractedField = Field(default_factory=ExtractedField)
    document_number: ExtractedField = Field(default_factory=ExtractedField)


class CitizenshipDocumentFields(BaseModel):
    certificate_number: ExtractedField = Field(default_factory=ExtractedField)
    full_name_ne: ExtractedField = Field(default_factory=ExtractedField)
    full_name_en: ExtractedField = Field(default_factory=ExtractedField)
    gender: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth_bs: ExtractedDateField = Field(default_factory=ExtractedDateField)
    date_of_birth_ad: ExtractedDateField = Field(default_factory=ExtractedDateField)
    place_of_birth: ExtractedField = Field(default_factory=ExtractedField)
    permanent_address: ExtractedField = Field(default_factory=ExtractedField)
    district: ExtractedField = Field(default_factory=ExtractedField)
    municipality: ExtractedField = Field(default_factory=ExtractedField)
    ward_number: ExtractedField = Field(default_factory=ExtractedField)
    father_name: ExtractedField = Field(default_factory=ExtractedField)
    father_address: ExtractedField = Field(default_factory=ExtractedField)
    father_citizenship: ExtractedField = Field(default_factory=ExtractedField)
    mother_name: ExtractedField = Field(default_factory=ExtractedField)
    mother_address: ExtractedField = Field(default_factory=ExtractedField)
    mother_citizenship: ExtractedField = Field(default_factory=ExtractedField)
    spouse_name: ExtractedField = Field(default_factory=ExtractedField)
    spouse_address: ExtractedField = Field(default_factory=ExtractedField)
    spouse_citizenship: ExtractedField = Field(default_factory=ExtractedField)
    citizenship_type: ExtractedField = Field(default_factory=ExtractedField)
    issuing_authority: ExtractedField = Field(default_factory=ExtractedField)
    issuing_district: ExtractedField = Field(default_factory=ExtractedField)
    issue_date_bs: ExtractedDateField = Field(default_factory=ExtractedDateField)
    issue_date_ad: ExtractedDateField = Field(default_factory=ExtractedDateField)


class PassportDocumentFields(BaseModel):
    given_name: ExtractedField = Field(default_factory=ExtractedField)
    surname: ExtractedField = Field(default_factory=ExtractedField)
    full_name: ExtractedField = Field(default_factory=ExtractedField)
    passport_number: ExtractedField = Field(default_factory=ExtractedField)
    passport_type: ExtractedField = Field(default_factory=ExtractedField)
    country_code: ExtractedField = Field(default_factory=ExtractedField)
    nationality: ExtractedField = Field(default_factory=ExtractedField)
    gender: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth: ExtractedDateField = Field(default_factory=ExtractedDateField)
    place_of_birth: ExtractedField = Field(default_factory=ExtractedField)
    issue_date: ExtractedDateField = Field(default_factory=ExtractedDateField)
    expiry_date: ExtractedDateField = Field(default_factory=ExtractedDateField)
    issuing_authority: ExtractedField = Field(default_factory=ExtractedField)
    personal_identification_number: ExtractedField = Field(default_factory=ExtractedField)
    mrz: ExtractedField = Field(default_factory=ExtractedField)
    father_name: ExtractedField = Field(default_factory=ExtractedField)
    mother_name: ExtractedField = Field(default_factory=ExtractedField)
    spouse_name: ExtractedField = Field(default_factory=ExtractedField)


class DrivingLicenseDocumentFields(BaseModel):
    license_number: ExtractedField = Field(default_factory=ExtractedField)
    full_name: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth_ad: ExtractedDateField = Field(default_factory=ExtractedDateField)
    date_of_birth_bs: ExtractedDateField = Field(default_factory=ExtractedDateField)
    gender: ExtractedField = Field(default_factory=ExtractedField)
    address: ExtractedField = Field(default_factory=ExtractedField)
    parent_or_spouse_name: ExtractedField = Field(default_factory=ExtractedField)
    citizenship_number: ExtractedField = Field(default_factory=ExtractedField)
    passport_number: ExtractedField = Field(default_factory=ExtractedField)
    blood_group: ExtractedField = Field(default_factory=ExtractedField)
    license_category: ExtractedField = Field(default_factory=ExtractedField)
    license_type: ExtractedField = Field(default_factory=ExtractedField)
    issue_date: ExtractedDateField = Field(default_factory=ExtractedDateField)
    expiry_date: ExtractedDateField = Field(default_factory=ExtractedDateField)
    issuing_office: ExtractedField = Field(default_factory=ExtractedField)
    issuing_authority: ExtractedField = Field(default_factory=ExtractedField)
    contact_number: ExtractedField = Field(default_factory=ExtractedField)


class NationalIdDocumentFields(BaseModel):
    national_id_number: ExtractedField = Field(default_factory=ExtractedField)
    full_name: ExtractedField = Field(default_factory=ExtractedField)
    date_of_birth_bs: ExtractedDateField = Field(default_factory=ExtractedDateField)
    date_of_birth_ad: ExtractedDateField = Field(default_factory=ExtractedDateField)
    gender: ExtractedField = Field(default_factory=ExtractedField)
    nationality: ExtractedField = Field(default_factory=ExtractedField)
    permanent_address: ExtractedField = Field(default_factory=ExtractedField)
    temporary_address: ExtractedField = Field(default_factory=ExtractedField)
    citizenship_number: ExtractedField = Field(default_factory=ExtractedField)
    citizenship_type: ExtractedField = Field(default_factory=ExtractedField)
    father_name: ExtractedField = Field(default_factory=ExtractedField)
    mother_name: ExtractedField = Field(default_factory=ExtractedField)
    grandfather_name: ExtractedField = Field(default_factory=ExtractedField)
    grandmother_name: ExtractedField = Field(default_factory=ExtractedField)
    spouse_name: ExtractedField = Field(default_factory=ExtractedField)
    contact_number: ExtractedField = Field(default_factory=ExtractedField)
    card_issue_date: ExtractedDateField = Field(default_factory=ExtractedDateField)
    issuing_authority: ExtractedField = Field(default_factory=ExtractedField)


class LegacyDocumentFields(BaseModel):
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


class DocumentExtraction(BaseModel):
    document_id: UUID
    document_type: Literal["citizenship", "passport", "driving_license", "national_identity_card", "other"] = "citizenship"
    raw_ocr_text: list[OCRLine]
    refined_ocr_text: list[OCRLine] = Field(default_factory=list)
    fields: LegacyDocumentFields
    common_fields: CommonPersonalFields = Field(default_factory=CommonPersonalFields)
    document_fields: dict[str, ExtractedField | ExtractedDateField] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    extracted_data: dict[str, object] = Field(default_factory=dict)
    field_confidence: dict[str, float | None] = Field(default_factory=dict)
    review_required: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    approved_at: str | None = None
