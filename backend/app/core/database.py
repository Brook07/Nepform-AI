"""Small SQLite persistence layer for one local, unauthenticated prototype profile."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.schemas.citizenship import CitizenshipExtraction, ExtractedField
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
                    extraction_json TEXT NOT NULL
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

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="seconds")

    def save_document(self, extraction: CitizenshipExtraction) -> None:
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO documents (id, document_type, created_at, extraction_json) VALUES (?, ?, ?, ?)",
                (
                    str(extraction.document_id), extraction.document_type, self._now(),
                    extraction.model_dump_json(),
                ),
            )

    def get_document(self, document_id: UUID) -> CitizenshipExtraction | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT extraction_json FROM documents WHERE id = ?", (str(document_id),)
            ).fetchone()
        return CitizenshipExtraction.model_validate_json(row[0]) if row else None

    def update_document(self, extraction: CitizenshipExtraction) -> None:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE documents SET extraction_json = ? WHERE id = ?",
                (extraction.model_dump_json(), str(extraction.document_id)),
            )
            if cursor.rowcount != 1:
                raise KeyError("Document not found")

    def delete_document(self, document_id: UUID) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM documents WHERE id = ?", (str(document_id),))
            if cursor.rowcount:
                remaining = connection.execute("SELECT 1 FROM profile_fields LIMIT 1").fetchone()
                if remaining is None:
                    connection.execute("DELETE FROM profiles WHERE id = 'local'")
        return cursor.rowcount == 1

    def confirm_profile(self, document_ids: list[UUID]) -> ProfileResponse:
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
                    field = ExtractedField.model_validate(field_data)
                    if field.user_verified and field.normalized_value is not None:
                        verified_fields.append((key, str(document_id), field.model_dump_json()))
                if extraction.document_type != "citizenship":
                    for group_name, group in (("common_fields", extraction.common_fields), ("document_fields", extraction.document_fields)):
                        values = group.model_dump() if hasattr(group, "model_dump") else group
                        for key, field_data in values.items():
                            field = ExtractedField.model_validate(field_data)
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
                connection.execute(
                    "INSERT INTO profile_fields (profile_id, field_key, source_document_id, field_json) "
                    "VALUES ('local', ?, ?, ?) ON CONFLICT(profile_id, field_key) DO UPDATE SET "
                    "source_document_id = excluded.source_document_id, field_json = excluded.field_json",
                    (key, document_id, field_json),
                )
            fields = {
                row["field_key"]: ExtractedField.model_validate_json(row["field_json"])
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
            fields={row["field_key"]: ExtractedField.model_validate_json(row["field_json"]) for row in rows},
        )

    def delete_profile(self) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM profiles WHERE id = 'local'")
        return cursor.rowcount == 1

    def list_documents(self) -> list[dict[str, str]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT id, document_type, created_at FROM documents ORDER BY created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]
