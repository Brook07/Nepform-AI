"""Review and confirmed profile schemas."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.documents import LegacyDocumentFields, ExtractedDateField, ExtractedField, FieldStatus


class FieldReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    normalized_value: str | None = Field(default=None, max_length=2000)
    status: FieldStatus | None = None
    user_verified: bool = False

    @model_validator(mode="after")
    def verified_requires_value(self) -> "FieldReviewRequest":
        if self.user_verified and not (self.normalized_value or "").strip():
            raise ValueError("Confirming a field requires a value")
        return self


class ProfileConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[UUID] = Field(min_length=1, max_length=20)
    replace_existing: list[str] = Field(default_factory=list, max_length=100)


class DocumentApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replace_existing: list[str] = Field(default_factory=list, max_length=100)


class ProfileFieldUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    source_field_key: str = Field(min_length=1, max_length=200)
    normalized_value: str = Field(min_length=1, max_length=2000)
    replace_existing: bool = False


class ProfileField(BaseModel):
    field_key: str
    value: ExtractedField


class ProfileResponse(BaseModel):
    confirmed: bool
    confirmed_at: str | None = None
    fields: dict[str, ExtractedDateField | ExtractedField] = Field(default_factory=dict)


def is_canonical_field(field_key: str) -> bool:
    return field_key in LegacyDocumentFields.model_fields
