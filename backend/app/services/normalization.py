"""Conservative value normalization that preserves source text."""

import re
import unicodedata

_NEPALI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_WHITESPACE = re.compile(r"\s+")


def normalize_nepali_digits(value: str) -> str:
    """Convert Nepali numerals to Arabic numerals without changing other text."""
    return value.translate(_NEPALI_DIGITS)


def normalize_candidate(value: str) -> str:
    """Normalize Unicode, digits and whitespace; never translate or transliterate."""
    normalized = unicodedata.normalize("NFC", value).translate(_NEPALI_DIGITS)
    return _WHITESPACE.sub(" ", normalized).strip()
