"""SQLite profile persistence and source-driven deletion tests."""

from uuid import uuid4

import pytest

from app.core.database import SQLiteStore
from app.schemas.citizenship import FieldStatus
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
