"""Configuration tests for Gemini key selection."""

from app.services.gemini_extraction import _configured_extraction_provider, _gemini_api_key


def test_gemini_key_1_takes_priority(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY_1", "first-test-key")
    monkeypatch.setenv("GEMINI_API_KEY_2", "second-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "legacy-test-key")
    assert _gemini_api_key() == "first-test-key"


def test_secondary_gemini_key_is_fallback(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY_1", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "primary-test-key")
    monkeypatch.setenv("GEMINI_API_KEY_2", "secondary-test-key")
    assert _gemini_api_key() == "secondary-test-key"


def test_legacy_gemini_key_remains_supported(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY_1", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "primary-test-key")
    monkeypatch.delenv("GEMINI_API_KEY_2", raising=False)
    assert _gemini_api_key() == "primary-test-key"


def test_gemini_key_may_be_unset(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY_1", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY_2", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert _gemini_api_key() == ""


def test_missing_provider_defaults_to_gemini_even_if_deepseek_key_exists(monkeypatch):
    monkeypatch.delenv("EXTRACTION_PROVIDER", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "old-deepseek-test-key")
    assert _configured_extraction_provider() == "gemini"


def test_deepseek_requires_explicit_provider_selection(monkeypatch):
    monkeypatch.setenv("EXTRACTION_PROVIDER", "deepseek")
    assert _configured_extraction_provider() == "deepseek"
