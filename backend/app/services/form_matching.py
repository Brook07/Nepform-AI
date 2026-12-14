"""Conservative dictionary-first profile matching for page fields."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.schemas.forms import DetectedField, FieldMatch
from app.services.semantic_matcher import SimilarityModel

# Keep similarly named date fields distinct. Generic date labels are intentionally absent.
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "full_name_ne": ("पूरा नाम", "पुरा नाम", "नाम", "नाम थर", "व्यक्तिको नाम", "नाम (नेपाली)"),
    "full_name_en": ("full name", "full name english", "full name in english", "name", "name in english", "नाम अंग्रेजीमा"),
    "first_name": ("first name", "given name", "givenname", "fname", "प्रथम नाम"),
    "last_name": ("last name", "surname", "family name", "familyname", "lname", "थर"),
    "date_of_birth_bs": ("date of birth", "birth date", "dob", "जन्म मिति", "जन्ममिति", "जन्म मिति (बि.सं.)", "जन्म मिति बि.सं."),
    "date_of_birth_ad": ("date of birth ad", "birth date ad", "जन्म मिति इस्वी"),
    "nationality": ("nationality", "citizenship country", "राष्ट्रियता"),
    "citizenship_number": ("citizenship number", "citizenship no", "नागरिकता नम्बर", "नागरिकता नं", "नागरिकता प्रमाणपत्र नम्बर"),
    "national_id_number": ("national id number", "national id no", "national identity number", "national identity card number", "राष्ट्रिय परिचयपत्र नम्बर", "राष्ट्रिय परिचयपत्र नं"),
    "gender": ("gender", "sex", "लिङ्ग", "लिंग"),
    "father_name": ("father name", "father's name", "father full name", "बुवाको नाम", "पिताको नाम", "बाबुको नाम"),
    "mother_name": ("mother name", "mother's name", "mother full name", "आमाको नाम", "माताको नाम"),
    "permanent_address": ("permanent address", "स्थायी ठेगाना", "स्थायी ठेगाना", "स्थायी बसोबास"),
    "temporary_address": ("temporary address", "current address", "अस्थायी ठेगाना"),
    "passport_number": ("passport number", "passport no", "passport #", "पासपोर्ट नम्बर"),
    "license_number": ("driving license number", "driving licence number", "license number", "licence number", "सवारी चालक अनुमतिपत्र नम्बर"),
    "phone_number": ("phone number", "mobile number", "telephone", "contact number", "फोन नम्बर", "मोबाइल नम्बर"),
    "email_address": ("email", "email address", "e-mail"),
    "district": ("district", "जिल्ला"),
    "municipality": ("municipality", "rural municipality", "नगरपालिका", "गाउँपालिका", "पालिका"),
    "ward_number": ("ward number", "ward no", "ward", "वडा नम्बर", "वडा नं", "वडा"),
    "issuing_authority": ("issuing authority", "issued by", "जारी गर्ने निकाय", "जारी गर्ने कार्यालय"),
    "issue_date_bs": ("issue date", "date of issue", "जारी मिति", "जारी मिति (बि.सं.)"),
    "issue_date_ad": ("issue date ad", "date of issue ad", "जारी मिति इस्वी"),
}

FIELD_DESCRIPTIONS: dict[str, tuple[str, ...]] = {
    "full_name_ne": ("full legal name written in Nepali", "नेपालीमा पूरा नाम"),
    "full_name_en": ("full legal name written in English", "अंग्रेजीमा पूरा नाम"),
    "date_of_birth_bs": ("birth date in Bikram Sambat calendar", "जन्म भएको मिति बि.सं."),
    "date_of_birth_ad": ("birth date in Gregorian calendar", "जन्म मिति इस्वी संवत"),
    "citizenship_number": ("citizenship certificate identification number", "नागरिकताको प्रमाणपत्र नम्बर"),
    "national_id_number": ("national identity card number", "राष्ट्रिय परिचयपत्र नम्बर"),
    "gender": ("gender or sex", "लिङ्ग"),
    "father_name": ("father's full name", "बुबाको पूरा नाम"),
    "mother_name": ("mother's full name", "आमाको पूरा नाम"),
    "permanent_address": ("permanent residential address", "स्थायी बसोबासको ठेगाना"),
    "district": ("district of residence", "बसोबास गर्ने जिल्ला"),
    "municipality": ("municipality or local government", "स्थानीय तह नगरपालिका गाउँपालिका"),
    "ward_number": ("ward number", "वडा नम्बर"),
    "issuing_authority": ("government office that issued the citizenship document", "नागरिकता जारी गर्ने सरकारी कार्यालय"),
    "issue_date_bs": ("date when citizenship certificate was issued in Bikram Sambat", "नागरिकता जारी भएको मिति बि.सं."),
    "issue_date_ad": ("date when citizenship certificate was issued in Gregorian calendar", "नागरिकता जारी भएको मिति इस्वी संवत"),
    "first_name": ("person's given or first name", "व्यक्तिको पहिलो नाम"),
    "last_name": ("person's surname or family name", "व्यक्तिको थर"),
    "nationality": ("person's nationality or citizenship country", "राष्ट्रियता"),
    "temporary_address": ("temporary or current residential address", "अस्थायी बसोबासको ठेगाना"),
    "passport_number": ("passport identification number", "राहदानी नम्बर"),
    "license_number": ("driving license identification number", "सवारी चालक अनुमतिपत्र नम्बर"),
    "phone_number": ("personal phone or mobile contact number", "व्यक्तिगत फोन नम्बर"),
    "email_address": ("personal email address", "इमेल ठेगाना"),
}

PROFILE_FIELD_FALLBACKS: dict[str, tuple[str, ...]] = {
    "full_name_ne": ("common_fields.full_name",),
    "full_name_en": ("common_fields.full_name", "document_fields.full_name"),
    "first_name": ("document_fields.given_name",),
    "last_name": ("document_fields.surname",),
    "date_of_birth_bs": ("document_fields.date_of_birth_bs", "common_fields.date_of_birth"),
    "date_of_birth_ad": ("document_fields.date_of_birth_ad", "document_fields.date_of_birth", "common_fields.date_of_birth"),
    "citizenship_number": ("common_fields.document_number", "document_fields.citizenship_number"),
    "national_id_number": ("document_fields.national_id_number",),
    "gender": ("common_fields.gender", "document_fields.gender"),
    "nationality": ("common_fields.nationality", "document_fields.nationality"),
    "permanent_address": ("common_fields.address", "document_fields.permanent_address"),
    "temporary_address": ("document_fields.temporary_address",),
    "passport_number": ("document_fields.passport_number",),
    "license_number": ("document_fields.license_number",),
    "phone_number": ("document_fields.contact_number",),
}


def normalize_label(value: str) -> str:
    value = unicodedata.normalize("NFC", value).casefold()
    value = re.sub(r"[^\w\u0900-\u097f]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


ALIAS_LOOKUP = {
    normalize_label(alias): field for field, aliases in FIELD_ALIASES.items() for alias in aliases
}


def dictionary_match(label: str, name: str, element_id: str, context: str = "", aria_label: str = "") -> str | None:
    for candidate in (label, aria_label, name, element_id, context):
        normalized = normalize_label(candidate)
        if normalized in ALIAS_LOOKUP:
            return ALIAS_LOOKUP[normalized]
        # Combined bilingual labels commonly use slash/bullet separators. Do not
        # substring-match ordinary prose or a generic word such as name.
        for part in re.split(r"[/|·•]", candidate):
            part = normalize_label(part)
            if part in ALIAS_LOOKUP:
                return ALIAS_LOOKUP[part]
    return None


def profile_value(profile_fields: dict[str, Any], key: str) -> str | None:
    for candidate_key in (key, *PROFILE_FIELD_FALLBACKS.get(key, ())):
        field = profile_fields.get(candidate_key)
        if hasattr(field, "model_dump"):
            field = field.model_dump()
        if (
            candidate_key.endswith(".date_of_birth")
            and key in {"date_of_birth_bs", "date_of_birth_ad"}
            and isinstance(field, dict)
        ):
            required_calendar = "BS" if key.endswith("_bs") else "AD"
            if field.get("calendar") != required_calendar:
                continue
        value = field.get("normalized_value") if isinstance(field, dict) else None
        verified = field.get("user_verified", False) if isinstance(field, dict) else False
        status = field.get("status") if isinstance(field, dict) else None
        if verified and status == "found" and isinstance(value, str) and value.strip():
            return value
    return None


def _compatibility(field: DetectedField, key: str, value: str) -> tuple[str, str]:
    input_type = field.input_type.casefold()
    if input_type == "radio":
        options = {normalize_label(item) for item in field.options}
        if normalize_label(value) in options:
            return "compatible", "The reviewed value exactly matches one radio choice."
        return "incompatible", "No radio choice exactly matches the verified profile value."
    if input_type == "checkbox":
        return "incompatible", "Checkbox controls are detected but need explicit boolean field semantics."
    if input_type == "password" or any(token in field.autocomplete.casefold() for token in ("cc-", "password", "one-time-code")):
        return "incompatible", "Sensitive controls are excluded from filling."
    if input_type == "date":
        if key.endswith("_bs"):
            return "incompatible", "A BS date is not converted to the Gregorian format required by this control."
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return "compatible", "The value uses the date control's ISO format."
        return "incompatible", "The value does not use the date control's ISO format."
    if input_type == "number" and not re.fullmatch(r"\d+(?:\.\d+)?", value):
        return "incompatible", "The reviewed value is not numeric."
    if input_type == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        return "incompatible", "The reviewed value is not an email address."
    if field.control_type == "select":
        options = {normalize_label(item) for item in field.options}
        if not options:
            return "unknown", "Select option values were not available for compatibility checking."
        if normalize_label(value) not in options:
            return "incompatible", "No select option matches the reviewed value."
    if input_type == "tel" and not re.fullmatch(r"[+()\d\s.-]{5,30}", value):
        return "incompatible", "The reviewed value does not look like a telephone number."
    return "compatible", "The reviewed value fits this control type."


def match_fields(
    fields: list[DetectedField],
    profile_fields: dict[str, Any],
    semantic_model: SimilarityModel | None = None,
    threshold: float = 0.72,
    margin: float = 0.08,
    high_threshold: float = 0.90,
    low_threshold: float = 0.55,
) -> list[FieldMatch]:
    output: list[FieldMatch] = []
    for field in fields:
        original_label = field.label or field.name or field.element_id or field.placeholder
        label = normalize_label(" ".join((field.label, field.aria_label, field.name, field.element_id, field.placeholder, field.context, field.form_context)))
        exact_key = dictionary_match(
            field.label, field.name, field.element_id,
            " ".join((field.context, field.form_context)), field.aria_label,
        )
        if exact_key == "date_of_birth_bs" and field.input_type.casefold() == "date":
            # A browser date control expects Gregorian ISO dates. Prefer a
            # separately reviewed AD profile value when it exists.
            if profile_value(profile_fields, "date_of_birth_ad") is not None:
                exact_key = "date_of_birth_ad"
        key = exact_key
        method = "dictionary" if key else "none"
        confidence = 0.99 if key else 0.0
        explanation = "Matched a known bilingual field label." if key else "No safe field mapping was identified."

        # Semantic fallback is deliberately limited to sufficiently informative labels.
        if key is None and semantic_model is not None and len(label.replace(" ", "")) >= 5:
            candidates = list(FIELD_DESCRIPTIONS)
            candidate_text = [". ".join(FIELD_DESCRIPTIONS[item]) for item in candidates]
            scores = semantic_model.similarities(label, candidate_text)
            ranked = sorted(zip(candidates, scores), key=lambda item: item[1], reverse=True)
            if ranked and ranked[0][1] >= low_threshold and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= margin):
                key, confidence = ranked[0][0], max(0.0, min(1.0, ranked[0][1]))
                method = "semantic"
                explanation = "Semantic label similarity passed the confidence and ambiguity thresholds. Review this suggestion."
            else:
                explanation = "Semantic similarity was uncertain or ambiguous; no mapping was suggested."

        value = profile_value(profile_fields, key) if key else None
        confidence_band = "high" if key and (method == "dictionary" or confidence >= high_threshold) else "medium" if key and confidence >= threshold else "low"
        supported_control = not (field.input_type.casefold() in {"checkbox", "file", "password"})
        if key and value is None:
            output.append(FieldMatch(
                field_id=field.field_id, original_label=original_label, suggested_profile_field=key,
                control_type=field.control_type, input_type=field.input_type, semantic_category=key,
                method=method, confidence=confidence, confidence_band=confidence_band,
                explanation=f"{explanation} The profile has no user-confirmed value for this field.",
                compatibility="unmatched", supported=supported_control, has_profile_value=False,
                eligible_for_review=False,
            ))
            continue
        if not key:
            output.append(FieldMatch(
                field_id=field.field_id, original_label=original_label, control_type=field.control_type,
                input_type=field.input_type, method="none", confidence=0, confidence_band="low",
                explanation=explanation, compatibility="unmatched", supported=supported_control,
                has_profile_value=False, eligible_for_review=False,
            ))
            continue
        compatibility, compatibility_explanation = _compatibility(field, key, value)
        output.append(FieldMatch(
            field_id=field.field_id, original_label=original_label, suggested_profile_field=key,
            suggested_value=value, control_type=field.control_type, input_type=field.input_type,
            semantic_category=key, method=method, confidence=confidence, confidence_band=confidence_band,
            explanation=f"{explanation} {compatibility_explanation}", compatibility=compatibility,
            supported=supported_control, has_profile_value=True,
            eligible_for_review=supported_control and compatibility == "compatible" and confidence_band in {"high", "medium"},
        ))
    return output
