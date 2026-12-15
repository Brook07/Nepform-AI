"""Conservative checks for Nepali identity field candidates; never mutate source text."""

from __future__ import annotations

import calendar
import re

_DATE = re.compile(r"^(?P<year>\d{4})[-/.](?P<month>\d{1,2})[-/.](?P<day>\d{1,2})$")
_IDENTIFIER = re.compile(r"^[\w/ -]{4,40}$", re.UNICODE)


def validate_date(value: str, calendar_system: str | None) -> bool | None:
    """Return None when format is not machine-checkable; do not convert BS/AD."""
    digits = value.translate(str.maketrans("०१२३४५६७८९", "0123456789")).strip()
    match = _DATE.fullmatch(digits)
    if not match:
        return None
    year, month, day = (int(match.group(key)) for key in ("year", "month", "day"))
    if calendar_system == "AD":
        try:
            return 1 <= year <= 9999 and 1 <= day <= calendar.monthrange(year, month)[1]
        except ValueError:
            return False
    if calendar_system == "BS":
        # BS months vary by year; use broad calendar bounds and flag for review.
        return 1900 <= year <= 2200 and 1 <= month <= 12 and 1 <= day <= 32
    return None


def validate_document_number(value: str) -> bool | None:
    """Reject clearly malformed identifiers while avoiding undocumented formats."""
    compact = value.strip()
    if not compact:
        return False
    return bool(_IDENTIFIER.fullmatch(compact))


def values_conflict(values: list[str]) -> bool:
    """Detect distinct non-empty candidates without deciding which one is correct."""
    normalized = {" ".join(value.casefold().split()) for value in values if value.strip()}
    return len(normalized) > 1
