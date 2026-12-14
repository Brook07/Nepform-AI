"""SQLite persistence for local document review and the single local profile."""

from __future__ import annotations

import os
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.schemas.citizenship import CitizenshipExtraction, ExtractedDateField, ExtractedField, FieldProvenance, FieldStatus
from app.schemas.profile import ProfileResponse


def default_database_path() -> Path:
    configured = os.environ.get("NEPFORM_DB_PATH")
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / "data" / "nepform.sqlite3"


class SQLiteStore:
    """Persist OCR results and explicitly user-confirmed profile values."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else default_database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self):
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    document_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    extraction_json TEXT NOT NULL,
                    image_mime TEXT,
                    image_data BLOB,
                    approved_at TEXT
                );
                CREATE TABLE IF NOT EXISTS profiles (
                    id TEXT PRIMARY KEY CHECK (id = 'local'),
                    confirmed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profile_fields (
                    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    field_key TEXT NOT NULL,
                    source_document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    field_json TEXT NOT NULL,
                    PRIMARY KEY(profile_id, field_key)
                );
                """
            )
            # Additive schema migration keeps existing local databases readable.
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(documents)")}
            for name, declaration in (
                ("image_mime", "TEXT"),
                ("image_data", "BLOB"),
                ("approved_at", "TEXT"),
            ):
                if name not in columns:
                    connection.execute(f"ALTER TABLE documents ADD COLUMN {name} {declaration}")

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="seconds")

    def save_document(
        self,
        extraction: CitizenshipExtraction,
        image_data: bytes | None = None,
        image_mime: str | None = None,
    ) -> None:
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO documents (id, document_type, created_at, extraction_json, image_mime, image_data) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    str(extraction.document_id), extraction.document_type, self._now(),
                    extraction.model_dump_json(), image_mime, image_data,
                ),
            )

    def get_document(self, document_id: UUID) -> CitizenshipExtraction | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT extraction_json, approved_at FROM documents WHERE id = ?", (str(document_id),)
            ).fetchone()
        if row is None:
            return None
        extraction = CitizenshipExtraction.model_validate_json(row["extraction_json"])
        extraction.approved_at = row["approved_at"]
        return extraction

    def update_document(self, extraction: CitizenshipExtraction) -> None:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE documents SET extraction_json = ? WHERE id = ?",
                (extraction.model_dump_json(), str(extraction.document_id)),
            )
            if cursor.rowcount != 1:
                raise KeyError("Document not found")

    def get_document_image(self, document_id: UUID) -> tuple[bytes, str] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT image_data, image_mime FROM documents WHERE id = ?", (str(document_id),)
            ).fetchone()
        if row is None or row["image_data"] is None or row["image_mime"] is None:
            return None
        return bytes(row["image_data"]), str(row["image_mime"])

    def delete_document(self, document_id: UUID) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM documents WHERE id = ?", (str(document_id),))
            if cursor.rowcount:
                remaining = connection.execute("SELECT 1 FROM profile_fields LIMIT 1").fetchone()
                if remaining is None:
                    connection.execute("DELETE FROM profiles WHERE id = 'local'")
        return cursor.rowcount == 1

    def confirm_profile(
        self, document_ids: list[UUID], replace_existing: list[str] | None = None,
    ) -> ProfileResponse:
        replace_existing = set(replace_existing or [])
        with self._connection() as connection:
            verified_fields: list[tuple[str, str, str]] = []
            for document_id in document_ids:
                row = connection.execute(
                    "SELECT extraction_json FROM documents WHERE id = ?", (str(document_id),)
                ).fetchone()
                if row is None:
                    raise KeyError("Document not found")
                extraction = CitizenshipExtraction.model_validate_json(row[0])
                for key, field_data in extraction.fields.model_dump().items():
                    field = self._profile_field(field_data)
                    if field.user_verified and field.normalized_value is not None:
                        verified_fields.append((key, str(document_id), field.model_dump_json()))
                for group_name, group in (("common_fields", extraction.common_fields), ("document_fields", extraction.document_fields)):
                    values = group.model_dump() if hasattr(group, "model_dump") else group
                    for key, field_data in values.items():
                        field = self._profile_field(field_data)
                        if field.user_verified and field.normalized_value is not None:
                            verified_fields.append((f"{group_name}.{key}", str(document_id), field.model_dump_json()))
            if not verified_fields:
                raise ValueError("No user-confirmed fields found")

            connection.execute(
                "INSERT INTO profiles (id, confirmed_at) VALUES ('local', ?) "
                "ON CONFLICT(id) DO UPDATE SET confirmed_at = excluded.confirmed_at",
                (self._now(),),
            )
            confirmed_at = connection.execute(
                "SELECT confirmed_at FROM profiles WHERE id = 'local'"
            ).fetchone()[0]
            for key, document_id, field_json in verified_fields:
                existing = connection.execute(
                    "SELECT field_json FROM profile_fields WHERE profile_id = 'local' AND field_key = ?",
                    (key,),
                ).fetchone()
                if existing:
                    previous = self._profile_field_json(existing["field_json"])
                    incoming = self._profile_field_json(field_json)
                    if previous.normalized_value != incoming.normalized_value and key not in replace_existing:
                        raise ProfileConflictError(key)
                connection.execute(
                    "INSERT INTO profile_fields (profile_id, field_key, source_document_id, field_json) "
                    "VALUES ('local', ?, ?, ?) ON CONFLICT(profile_id, field_key) DO UPDATE SET "
                    "source_document_id = excluded.source_document_id, field_json = excluded.field_json",
                    (key, document_id, field_json),
                )
            fields = {
                row["field_key"]: self._profile_field_json(row["field_json"])
                for row in connection.execute(
                    "SELECT field_key, field_json FROM profile_fields WHERE profile_id = 'local'"
                ).fetchall()
            }
        return ProfileResponse(confirmed=True, confirmed_at=confirmed_at, fields=fields)

    def get_profile(self) -> ProfileResponse:
        with self._connection() as connection:
            profile = connection.execute(
                "SELECT confirmed_at FROM profiles WHERE id = 'local'"
            ).fetchone()
            rows = connection.execute(
                "SELECT field_key, field_json FROM profile_fields WHERE profile_id = 'local'"
            ).fetchall()
        return ProfileResponse(
            confirmed=profile is not None,
            confirmed_at=profile[0] if profile else None,
            fields={row["field_key"]: self._profile_field_json(row["field_json"]) for row in rows},
        )

    def update_profile_field(
        self, field_key: str, document_id: UUID, source_field_key: str,
        normalized_value: str, replace_existing: bool = False,
    ) -> ProfileResponse:
        """Save an explicitly verified profile value with document provenance."""
        if field_key != source_field_key:
            raise ValueError("Profile field key must match its reviewed source field")
        extraction = self.get_document(document_id)
        if extraction is None:
            raise KeyError("Document not found")
        source_field = self._document_field(extraction, source_field_key)
        if source_field is None:
            raise KeyError("Source field not found")
        if not normalized_value.strip():
            raise ValueError("Profile values cannot be empty")
        field = source_field.model_copy(update={
            "status": FieldStatus.FOUND,
            "normalized_value": normalized_value.strip(),
            "user_verified": True,
            "user_corrected": source_field.user_corrected or normalized_value.strip() != source_field.normalized_value,
            "source": FieldProvenance(
                document_id=document_id,
                line_indices=source_field.source.line_indices if source_field.source else [],
                method="user_review",
            ),
        })
        with self._connection() as connection:
            existing = connection.execute(
                "SELECT field_json FROM profile_fields WHERE profile_id = 'local' AND field_key = ?",
                (field_key,),
            ).fetchone()
            if existing and self._profile_field_json(existing["field_json"]).normalized_value != field.normalized_value and not replace_existing:
                raise ProfileConflictError(field_key)
            connection.execute(
                "INSERT INTO profiles (id, confirmed_at) VALUES ('local', ?) "
                "ON CONFLICT(id) DO UPDATE SET confirmed_at = excluded.confirmed_at",
                (self._now(),),
            )
            connection.execute(
                "INSERT INTO profile_fields (profile_id, field_key, source_document_id, field_json) "
                "VALUES ('local', ?, ?, ?) ON CONFLICT(profile_id, field_key) DO UPDATE SET "
                "source_document_id = excluded.source_document_id, field_json = excluded.field_json",
                (field_key, str(document_id), field.model_dump_json()),
            )
        return self.get_profile()

    @staticmethod
    def _document_field(extraction: CitizenshipExtraction, field_key: str) -> ExtractedField | None:
        if field_key.startswith("common_fields."):
            key = field_key.split(".", 1)[1]
            return getattr(extraction.common_fields, key, None)
        if field_key.startswith("document_fields."):
            return extraction.document_fields.get(field_key.split(".", 1)[1])
        return getattr(extraction.fields, field_key, None)

    @staticmethod
    def _profile_field(field_data: object) -> ExtractedField | ExtractedDateField:
        if isinstance(field_data, (ExtractedField, ExtractedDateField)):
            return field_data
        if isinstance(field_data, dict) and ("calendar" in field_data or "normalized_date" in field_data):
            return ExtractedDateField.model_validate(field_data)
        return ExtractedField.model_validate(field_data)

    @classmethod
    def _profile_field_json(cls, field_json: str) -> ExtractedField | ExtractedDateField:
        data = json.loads(field_json)
        return cls._profile_field(data)

    def delete_profile(self) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM profiles WHERE id = 'local'")
        return cursor.rowcount == 1

    def list_documents(self) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT id, document_type, created_at, approved_at, "
                "CASE WHEN image_data IS NULL THEN 0 ELSE 1 END AS has_image "
                "FROM documents ORDER BY created_at DESC"
            ).fetchall()
        return [
            {**dict(row), "has_image": bool(row["has_image"])}
            for row in rows
        ]

    def approve_document(
        self, document_id: UUID, replace_existing: list[str] | None = None,
    ) -> ProfileResponse:
        """Mark a reviewed document approved and transfer its verified fields."""
        extraction = self.get_document(document_id)
        if extraction is None:
            raise KeyError("Document not found")
        profile = self.confirm_profile([document_id], replace_existing)
        approved_at = self._now()
        with self._connection() as connection:
            connection.execute("UPDATE documents SET approved_at = ? WHERE id = ?", (approved_at, str(document_id)))
        extraction.approved_at = approved_at
        return profile


class ProfileConflictError(ValueError):
    """A verified value differs from the existing profile value."""

    def __init__(self, field_key: str) -> None:
        self.field_key = field_key
        super().__init__(f"Profile field '{field_key}' already has a different verified value")
