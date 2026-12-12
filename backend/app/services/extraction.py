"""Rule-based candidate extraction for a limited citizenship layout family."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable
from uuid import UUID

from app.schemas.citizenship import (
    CitizenshipExtraction, CitizenshipFields, ExtractedField, FieldProvenance,
    FieldStatus, OCRLine,
)
from app.services.normalization import normalize_candidate


@dataclass(frozen=True)
class FieldRule:
    field_name: str
    labels: tuple[str, ...]
    language: str


RULES: tuple[FieldRule, ...] = (
    FieldRule("full_name_ne", ("पूरा नाम", "नाम थर", "नामथर", "नाम"), "ne"),
    FieldRule("full_name_en", ("full name", "name"), "en"),
    FieldRule("date_of_birth_bs", ("date of birth (bs)", "date of birth bs", "जन्म मिति", "जन्ममिति"), "ne"),
    FieldRule("date_of_birth_ad", ("date of birth (ad)", "date of birth ad", "dob (ad)"), "en"),
    FieldRule("citizenship_number", ("citizenship certificate no.", "citizenship certificate number", "citizenship no.", "citizenship number", "नागरिकता प्रमाणपत्र नं", "नागरिकता नम्बर", "नागरिकता नं"), "mixed"),
    FieldRule("gender", ("लिङ्ग", "लिंग", "sex", "gender"), "mixed"),
    FieldRule("father_name", ("father's name", "father name", "बुबाको नाम", "बाबुको नाम", "पिताको नाम"), "mixed"),
    FieldRule("mother_name", ("mother's name", "mother name", "आमाको नाम", "माताको नाम"), "mixed"),
    FieldRule("permanent_address", ("permanent address", "स्थायी ठेगाना", "स्थायी पता"), "mixed"),
    FieldRule("district", ("district", "जिल्ला"), "mixed"),
    FieldRule("municipality", ("metropolitan city", "rural municipality", "municipality", "नगरपालिका", "महानगरपालिका", "गाउँपालिका", "उपमहानगरपालिका"), "mixed"),
    FieldRule("ward_number", ("ward no.", "ward no", "ward number", "ward", "वडा नं", "वडा नम्बर", "वडा"), "mixed"),
    FieldRule("issuing_authority", ("issuing authority", "issuing office", "issued by", "जारी गर्ने कार्यालय", "जारी कार्यालय"), "mixed"),
    FieldRule("issue_date_bs", ("issue date (bs)", "issue date bs", "जारी मिति", "जारी मितिः"), "mixed"),
    FieldRule("issue_date_ad", ("issue date (ad)", "issue date ad"), "en"),
)

_UNREADABLE = {"xxx", "unreadable", "illegible", "पढ्न नसकिने", "अपठनीय", "???", "?", "-", "–", "—"}
_NOT_APPLICABLE = {"n/a", "na", "not applicable", "लागू नहुने", "लागु नहुने", "लागू हुँदैन"}
_AUTHORITY_LINE = re.compile(r"(?:जिल्ला\s+प्रशासन\s+कार्यालय|district\s+administration\s+office)", re.IGNORECASE)
_NEPALI_CHAR = re.compile(r"[\u0900-\u097f]")


def _normalized_label(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold().strip().rstrip(":ः#=-– ")


def _extract_label_value(line: str, labels: Iterable[str]) -> tuple[str | None, str | None]:
    """Return a matched label and remaining value, including compact OCR labels."""
    for label in sorted(labels, key=len, reverse=True):
        match = re.match(
            rf"^\s*({re.escape(label)})(?:(?:\s*[:ः=#–-]\s*)|(?:\s+)|(?=$))?(.*)$",
            line,
            re.IGNORECASE,
        )
        if match:
            return match.group(1), match.group(2).strip()
    return None, None


def _language(text: str, rule_language: str) -> str:
    has_nepali = bool(_NEPALI_CHAR.search(text))
    has_latin = any("a" <= char.casefold() <= "z" for char in text)
    if has_nepali and has_latin:
        return "mixed"
    if has_nepali:
        return "ne"
    if has_latin:
        return "en"
    return rule_language if rule_language in {"ne", "en"} else "unknown"


def _confidence(lines: list[OCRLine], indices: list[int]) -> float | None:
    scores = [lines[index].confidence for index in indices if lines[index].confidence is not None]
    return min(scores) if scores else None


def _status_for_value(value: str) -> FieldStatus:
    normalized = _normalized_label(value)
    if normalized in _NOT_APPLICABLE:
        return FieldStatus.NOT_APPLICABLE
    if normalized in _UNREADABLE:
        return FieldStatus.UNREADABLE
    return FieldStatus.FOUND


def _build_field(
    *, value: str, original: str, lines: list[OCRLine], indices: list[int],
    document_id: UUID, rule: FieldRule,
) -> ExtractedField:
    status = _status_for_value(value)
    return ExtractedField(
        status=status,
        original_text=original,
        normalized_value=normalize_candidate(value) if status == FieldStatus.FOUND else None,
        language=_language(original, rule.language),
        confidence=_confidence(lines, indices),
        source=FieldProvenance(document_id=document_id, line_indices=indices),
    )


def extract_citizenship(lines: list[OCRLine | str], document_id: UUID) -> CitizenshipExtraction:
    """Extract labelled candidates; missing values remain explicitly missing."""
    ocr_lines = [line if isinstance(line, OCRLine) else OCRLine(text=line) for line in lines]
    fields = CitizenshipFields()

    for rule in RULES:
        candidates: list[ExtractedField] = []
        for index, line in enumerate(ocr_lines):
            label, value = _extract_label_value(line.text, rule.labels)
            if label is None:
                continue
            source_indices = [index]
            original = line.text
            if not value:
                for next_index in range(index + 1, len(ocr_lines)):
                    following = ocr_lines[next_index].text.strip()
                    if not following:
                        continue
                    next_is_label = any(
                        _extract_label_value(following, other.labels)[0] is not None
                        for other in RULES
                    )
                    if not next_is_label:
                        value = following
                        original = f"{line.text}\n{ocr_lines[next_index].text}"
                        source_indices.append(next_index)
                    break
            if value:
                candidates.append(
                    _build_field(
                        value=value, original=original, lines=ocr_lines,
                        indices=source_indices, document_id=document_id, rule=rule,
                    )
                )
            else:
                candidates.append(
                    ExtractedField(
                        status=FieldStatus.UNREADABLE,
                        original_text=line.text,
                        language=_language(line.text, rule.language),
                        confidence=line.confidence,
                        source=FieldProvenance(document_id=document_id, line_indices=[index]),
                    )
                )

        if candidates:
            primary, *alternatives = candidates
            primary.alternatives = [
                item.normalized_value or item.original_text or "" for item in alternatives
            ]
            setattr(fields, rule.field_name, primary)

    authority_rule = next(rule for rule in RULES if rule.field_name == "issuing_authority")
    if fields.issuing_authority.status == FieldStatus.MISSING:
        for index, line in enumerate(ocr_lines):
            if _AUTHORITY_LINE.search(line.text):
                fields.issuing_authority = _build_field(
                    value=line.text, original=line.text, lines=ocr_lines, indices=[index],
                    document_id=document_id, rule=authority_rule,
                )
                break

    return CitizenshipExtraction(document_id=document_id, raw_ocr_text=ocr_lines, fields=fields)
