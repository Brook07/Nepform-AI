"""SQLite profile persistence and source-driven deletion tests."""

from uuid import uuid4

import pytest

from app.core.database import SQLiteStore
from app.schemas.citizenship import ExtractedDateField, FieldStatus
from app.services.extraction import extract_citizenship


def add_confirmed_document(store: SQLiteStore):
    extraction = extract_citizenship(
        ["Name: Sample Person", "District: Test District"], uuid4()
    )
    extraction.fields.full_name_en.user_verified = True
    store.save_document(extraction)
    store.update_document(extraction)
    return extraction


def test_confirmed_fields_are_persisted_with_source_and_can_be_deleted(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "profile.sqlite3")
    extraction = add_confirmed_document(store)

    profile = store.confirm_profile([extraction.document_id])
    saved = store.get_profile()

    assert profile.confirmed is True
    assert saved.fields["full_name_en"].normalized_value == "Sample Person"
    assert saved.fields["full_name_en"].user_verified is True
    assert saved.fields["full_name_en"].source.document_id == extraction.document_id
    assert "district" not in saved.fields

    assert store.delete_profile() is True
    assert store.get_profile().confirmed is False
    assert store.get_document(extraction.document_id) is not None


def test_deleting_source_document_cascades_confirmed_values(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "profile.sqlite3")
    extraction = add_confirmed_document(store)
    store.confirm_profile([extraction.document_id])

    assert store.delete_document(extraction.document_id) is True
    assert store.get_document(extraction.document_id) is None
    assert store.get_profile().fields == {}
    assert store.get_profile().confirmed is False


def test_profile_requires_a_user_confirmed_value(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "profile.sqlite3")
    extraction = extract_citizenship(["Name: Sample Person"], uuid4())
    store.save_document(extraction)

    with pytest.raises(ValueError, match="No user-confirmed"):
        store.confirm_profile([extraction.document_id])
    assert store.get_profile().confirmed is False


def test_user_review_can_replace_candidate_without_overwriting_ocr_source(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "profile.sqlite3")
    extraction = extract_citizenship(["Name: OCR Candidate"], uuid4())
    original = extraction.fields.full_name_en.original_text
    extraction.fields.full_name_en.normalized_value = "Corrected Name"
    extraction.fields.full_name_en.user_verified = True
    extraction.fields.full_name_en.status = FieldStatus.FOUND
    store.save_document(extraction)
    store.update_document(extraction)

    saved = store.get_document(extraction.document_id)
    assert saved.fields.full_name_en.original_text == original
    assert saved.fields.full_name_en.normalized_value == "Corrected Name"


def test_existing_database_is_upgraded_with_review_image_and_approval_columns(tmp_path) -> None:
    import sqlite3

    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            "CREATE TABLE documents (id TEXT PRIMARY KEY, document_type TEXT NOT NULL, created_at TEXT NOT NULL, extraction_json TEXT NOT NULL);"
            "CREATE TABLE profiles (id TEXT PRIMARY KEY CHECK (id = 'local'), confirmed_at TEXT NOT NULL);"
            "CREATE TABLE profile_fields (profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE, field_key TEXT NOT NULL, source_document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, field_json TEXT NOT NULL, PRIMARY KEY(profile_id, field_key));"
        )

    store = SQLiteStore(database)
    with store.connect() as connection:
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(documents)")}
    assert {"image_mime", "image_data", "approved_at"} <= columns


def test_profile_preserves_calendar_metadata_for_safe_date_matching(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "date-profile.sqlite3")
    extraction = extract_citizenship(["DOB: 2000-01-02"], uuid4())
    extraction.common_fields.date_of_birth = ExtractedDateField(
        status=FieldStatus.FOUND,
        original_text="2000-01-02",
        normalized_value="2000-01-02",
        calendar="AD",
        user_verified=True,
    )
    store.save_document(extraction)

    profile = store.confirm_profile([extraction.document_id])

    assert profile.fields["common_fields.date_of_birth"].calendar == "AD"
    assert store.get_profile().fields["common_fields.date_of_birth"].normalized_value == "2000-01-02"
