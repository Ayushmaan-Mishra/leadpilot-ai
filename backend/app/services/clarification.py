"""Clarification question selection using approved templates."""

from __future__ import annotations

from typing import Literal

from app.core.config import get_settings
from app.schemas.qualification import (
    ClarificationQuestion,
    QualificationExtraction,
)

Language = Literal["en", "hi", "hinglish"]

TEMPLATES: dict[str, dict[Language, tuple[str, str]]] = {
    "contact": {
        "en": ("tpl_contact_en", "Could you share the best email or phone number to reach you?"),
        "hi": ("tpl_contact_hi", "क्या आप अपना ईमेल या फ़ोन नंबर साझा कर सकते हैं?"),
        "hinglish": ("tpl_contact_hinglish", "Apna best email ya phone number share kar sakte ho?"),
    },
    "budget": {
        "en": ("tpl_budget_en", "Do you have a budget range in mind for this work?"),
        "hi": ("tpl_budget_hi", "क्या आपके पास इस काम के लिए कोई बजट सीमा है?"),
        "hinglish": ("tpl_budget_hinglish", "Is project ke liye koi budget range socha hai?"),
    },
    "timeline": {
        "en": ("tpl_timeline_en", "What timeline are you targeting to get started?"),
        "hi": ("tpl_timeline_hi", "आप कब तक शुरू करना चाहेंगे?"),
        "hinglish": ("tpl_timeline_hinglish", "Aap kab tak start karna chahte ho?"),
    },
    "authority": {
        "en": (
            "tpl_authority_en",
            "Are you the decision-maker for this purchase, or is someone else involved?",
        ),
        "hi": (
            "tpl_authority_hi",
            "क्या आप इस खरीद के निर्णयकर्ता हैं, या कोई और शामिल है?",
        ),
        "hinglish": (
            "tpl_authority_hinglish",
            "Kya aap decision-maker ho, ya kisi aur se approval lena hoga?",
        ),
    },
    "requirement": {
        "en": (
            "tpl_requirement_en",
            "Could you briefly describe the main problem or service you need?",
        ),
        "hi": (
            "tpl_requirement_hi",
            "कृपया संक्षेप में बताएं कि आपको किस समस्या या सेवा की आवश्यकता है?",
        ),
        "hinglish": (
            "tpl_requirement_hinglish",
            "Short mein batao — aapko kaunsi service / problem solve karni hai?",
        ),
    },
    "service": {
        "en": (
            "tpl_service_en",
            "Which service are you most interested in (for example web/app, automation, CRM, or consulting)?",
        ),
        "hi": (
            "tpl_service_hi",
            "आप किस सेवा में सबसे अधिक रुचि रखते हैं (जैसे वेब/ऐप, ऑटोमेशन, CRM, या कंसल्टिंग)?",
        ),
        "hinglish": (
            "tpl_service_hinglish",
            "Kaunsi service chahiye — web/app, automation, CRM, ya consulting?",
        ),
    },
}

FIELD_PRIORITY = ["contact", "budget", "timeline", "authority", "requirement", "service"]


def detect_language(text: str, declared: str | None = None) -> Language:
    if declared in {"en", "hi", "hinglish"}:
        return declared  # type: ignore[return-value]
    # Lightweight heuristic — good enough for template selection
    has_devanagari = any("\u0900" <= ch <= "\u097F" for ch in text)
    hinglish_tokens = ("hai", "hain", "chahiye", "karna", "mujhe", "apka", "aapko", "project")
    lower = text.lower()
    has_latin_hinglish = any(tok in lower.split() for tok in hinglish_tokens)
    if has_devanagari and has_latin_hinglish:
        return "hinglish"
    if has_devanagari:
        return "hi"
    if has_latin_hinglish and any(c.isascii() and c.isalpha() for c in text):
        return "hinglish"
    return "en"


def derive_missing_critical(
    extraction: QualificationExtraction,
    *,
    has_instagram: bool = False,
    lead_email: str | None = None,
    lead_phone: str | None = None,
) -> list[str]:
    missing: list[str] = []
    email = extraction.email or lead_email
    phone = extraction.phone or lead_phone
    if not email and not phone and not has_instagram:
        missing.append("contact")
    if extraction.budget_amount is None and extraction.budget_availability.value == "unknown":
        missing.append("budget")
    if not extraction.purchase_timeline and extraction.urgency.value == "unknown":
        missing.append("timeline")
    if extraction.decision_authority.value == "unknown":
        missing.append("authority")
    if not extraction.business_requirement:
        missing.append("requirement")
    if not extraction.requested_service:
        missing.append("service")

    # Prefer model-reported missing list when it uses stable names
    model_missing = [
        m.strip().lower()
        for m in extraction.missing_critical_information
        if m.strip().lower() in TEMPLATES
    ]
    if model_missing:
        # Intersection-priority: keep deterministic order, favour model hints
        ordered = [f for f in FIELD_PRIORITY if f in model_missing or f in missing]
        return ordered
    return [f for f in FIELD_PRIORITY if f in missing]


def build_clarifying_questions(
    missing_fields: list[str],
    *,
    language: Language = "en",
    max_questions: int | None = None,
) -> list[ClarificationQuestion]:
    limit = max_questions if max_questions is not None else get_settings().max_clarifying_questions
    limit = max(0, min(2, limit))  # hard cap of 2
    questions: list[ClarificationQuestion] = []
    for field in missing_fields:
        if len(questions) >= limit:
            break
        variants = TEMPLATES.get(field)
        if not variants:
            continue
        template_id, text = variants.get(language) or variants["en"]
        questions.append(
            ClarificationQuestion(
                id=f"q_{field}_{len(questions)+1}",
                field=field,
                language=language if language in variants else "en",
                text=text,
                template_id=template_id,
            )
        )
    return questions


def merge_extraction(
    previous: QualificationExtraction,
    incoming: QualificationExtraction,
) -> QualificationExtraction:
    """Merge newly provided info without overwriting verified values with nulls."""

    data = previous.model_dump()
    incoming_data = incoming.model_dump()

    for key, new_val in incoming_data.items():
        if key in {"evidence", "missing_critical_information", "sensitive_case_indicators", "opt_out_indicators"}:
            continue
        old_val = data.get(key)
        if new_val is None:
            continue
        if isinstance(new_val, str) and not new_val.strip():
            continue
        # Enum unknowns should not wipe known values
        if hasattr(new_val, "value") and str(new_val) == "unknown" and old_val not in (None, "unknown"):
            continue
        if str(new_val) == "unknown" and old_val not in (None, "unknown"):
            continue
        data[key] = new_val

    # Merge list fields (union)
    for list_key in (
        "missing_critical_information",
        "sensitive_case_indicators",
        "opt_out_indicators",
        "evidence",
    ):
        prev_list = list(data.get(list_key) or [])
        new_list = list(incoming_data.get(list_key) or [])
        if list_key == "evidence":
            combined = prev_list + [e for e in new_list if e not in prev_list]
            data[list_key] = combined
        else:
            seen = {str(x).lower() for x in prev_list}
            for item in new_list:
                if str(item).lower() not in seen:
                    prev_list.append(item)
                    seen.add(str(item).lower())
            data[list_key] = prev_list

    # Confidence: take max of known signals but allow slight bump when new facts arrive
    data["extraction_confidence"] = max(
        float(previous.extraction_confidence),
        float(incoming.extraction_confidence),
    )
    return QualificationExtraction.model_validate(data)
