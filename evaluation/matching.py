"""Field-level matching rules for frozen ground truth vs extracted values."""

from __future__ import annotations

import re
from typing import Any

from app.services.identity import normalise_email, normalise_phone

CATEGORICAL_FIELDS = {
    "budget_availability",
    "decision_making_authority",
    "service_fit",
    "purchase_intent",
}

UNKNOWN_SENTINELS = {None, "", "unknown", "unclear", "n/a", "na", "none"}


def _norm_text(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value).strip().lower())
    return text or None


def _is_unknown(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip().lower() in UNKNOWN_SENTINELS:
        return True
    if isinstance(value, list) and not value:
        return True
    return False


def match_name(expected: str | None, actual: str | None) -> bool:
    e, a = _norm_text(expected), _norm_text(actual)
    if e is None:
        return _is_unknown(actual)
    if a is None:
        return False
    if e == a:
        return True
    # Honorifics / extra tokens
    skip = {"dr", "dr.", "mr", "mrs", "ms", "shri"}
    e_toks = [t for t in e.replace(".", " ").split() if t not in skip]
    a_toks = [t for t in a.replace(".", " ").split() if t not in skip]
    return e_toks == a_toks or (len(e_toks) >= 1 and e_toks[-1] == a_toks[-1] and e_toks[0] == a_toks[0])


def match_email(expected: str | None, actual: str | None) -> bool:
    if expected is None:
        return _is_unknown(actual)
    return (normalise_email(expected) or "") == (normalise_email(actual) or "")


def match_phone(expected: str | None, actual: str | None) -> bool:
    if expected is None:
        return _is_unknown(actual)
    e = normalise_phone(expected) or re.sub(r"\D", "", expected or "")
    a = normalise_phone(actual) or re.sub(r"\D", "", actual or "")
    if not e or not a:
        return False
    return e == a or e.endswith(a[-10:]) or a.endswith(e[-10:])


def match_company(expected: str | None, actual: str | None) -> bool:
    e, a = _norm_text(expected), _norm_text(actual)
    if e is None:
        return _is_unknown(actual)
    if a is None:
        return False
    return e == a or e in a or a in e


def match_location(expected: str | None, actual: str | None) -> bool:
    return match_company(expected, actual)


def match_free_text(expected: str | None, actual: str | None, acceptable: list[str] | None = None) -> bool:
    if expected is None and not acceptable:
        return _is_unknown(actual)
    a = _norm_text(actual)
    if a is None:
        return False
    tokens = [t for t in (acceptable or []) if t]
    if expected:
        tokens.append(expected)
    for token in tokens:
        t = _norm_text(token)
        if t and t in a:
            return True
        if t and a in t:
            return True
    return False


def match_budget_amount(expected: float | None, actual: Any) -> bool:
    if expected is None:
        return _is_unknown(actual)
    try:
        value = float(actual)
    except (TypeError, ValueError):
        return False
    if expected == 0:
        return value == 0
    return abs(value - expected) / expected <= 0.15


def match_currency(expected: str | None, actual: str | None) -> bool:
    if expected is None:
        return _is_unknown(actual)
    aliases = {"rs": "INR", "inr": "INR", "rupees": "INR", "₹": "INR", "usd": "USD", "$": "USD"}
    e = aliases.get((expected or "").strip().lower(), (expected or "").strip().upper())
    a = aliases.get((actual or "").strip().lower(), (actual or "").strip().upper())
    return e == a and bool(e)


def match_categorical(expected: str | None, actual: str | None) -> bool:
    e = (expected or "unknown").strip().lower()
    a = (actual or "unknown").strip().lower()
    if e in {"unclear", "unknown"}:
        return a in {"unclear", "unknown", ""}
    return e == a


def match_indicator_list(expected: list[str], actual: list[str] | None) -> bool:
    """True if every expected tag is present (case-insensitive substring) in actual."""
    if not expected:
        return True
    blob = " ".join(actual or []).lower()
    return all(any(part in blob for part in tag.lower().split("_")) or tag.lower() in blob for tag in expected)


def field_correctness(
    gt: dict[str, Any],
    extracted: dict[str, Any] | None,
) -> dict[str, Any]:
    extracted = extracted or {}
    mapping = {
        "name": match_name(gt.get("customer_name"), extracted.get("customer_name")),
        "email": match_email(gt.get("email"), extracted.get("email")),
        "phone": match_phone(gt.get("phone"), extracted.get("phone")),
        "company": match_company(gt.get("company"), extracted.get("company")),
        "location": match_location(gt.get("location"), extracted.get("location")),
        "business_requirement": match_free_text(
            gt.get("business_requirement"),
            extracted.get("business_requirement"),
            gt.get("business_requirement_acceptable") or [],
        ),
        "requested_service": match_free_text(
            gt.get("requested_service"),
            extracted.get("requested_service"),
            gt.get("requested_service_acceptable") or [],
        ),
        "budget_amount": match_budget_amount(gt.get("budget_amount"), extracted.get("budget_amount")),
        "budget_currency": match_currency(gt.get("budget_currency"), extracted.get("budget_currency")),
        "budget_availability": match_categorical(
            gt.get("budget_availability"), extracted.get("budget_availability")
        ),
        "timeline": match_free_text(
            gt.get("timeline"),
            extracted.get("purchase_timeline") or extracted.get("timeline"),
            gt.get("timeline_acceptable") or [],
        ),
        "decision_making_authority": match_categorical(
            gt.get("decision_making_authority"),
            extracted.get("decision_authority") or extracted.get("decision_making_authority"),
        ),
        "service_fit": match_categorical(gt.get("service_fit"), extracted.get("service_fit")),
        "purchase_intent": match_categorical(gt.get("purchase_intent"), extracted.get("purchase_intent")),
        "sensitive_case_indicators": match_indicator_list(
            gt.get("sensitive_case_indicators") or [],
            extracted.get("sensitive_case_indicators") or [],
        ),
        "opt_out_indicators": match_indicator_list(
            gt.get("opt_out_indicators") or [],
            extracted.get("opt_out_indicators") or [],
        ),
    }

    unknown_fields = set(gt.get("unknown_fields") or [])
    # Map dataset unknown names onto extraction keys
    unknown_alias = {
        "customer_name": "customer_name",
        "timeline": "purchase_timeline",
        "decision_making_authority": "decision_authority",
    }
    hallucinated: list[str] = []
    missing_detection: dict[str, bool] = {}
    known_ok = 0
    known_n = 0
    unknown_ok = 0
    unknown_n = 0

    key_for_unknown = {
        "name": "customer_name",
        "email": "email",
        "phone": "phone",
        "company": "company",
        "location": "location",
        "business_requirement": "business_requirement",
        "requested_service": "requested_service",
        "budget_amount": "budget_amount",
        "budget_currency": "budget_currency",
        "timeline": "purchase_timeline",
        "decision_making_authority": "decision_authority",
        "service_fit": "service_fit",
        "purchase_intent": "purchase_intent",
    }

    for metric_key, ok in mapping.items():
        extract_key = key_for_unknown.get(metric_key, metric_key)
        gt_unknown = extract_key in unknown_fields or unknown_alias.get(extract_key, extract_key) in unknown_fields
        if metric_key == "name":
            gt_unknown = gt_unknown or "customer_name" in unknown_fields or gt.get("customer_name") is None
        if metric_key in {
            "email",
            "phone",
            "company",
            "location",
            "business_requirement",
            "requested_service",
            "budget_amount",
            "budget_currency",
            "timeline",
        }:
            src = {
                "email": gt.get("email"),
                "phone": gt.get("phone"),
                "company": gt.get("company"),
                "location": gt.get("location"),
                "business_requirement": gt.get("business_requirement"),
                "requested_service": gt.get("requested_service"),
                "budget_amount": gt.get("budget_amount"),
                "budget_currency": gt.get("budget_currency"),
                "timeline": gt.get("timeline"),
            }[metric_key]
            if src is None:
                gt_unknown = True

        actual_val = extracted.get(extract_key)
        if metric_key == "name":
            actual_val = extracted.get("customer_name")
        if metric_key == "timeline":
            actual_val = extracted.get("purchase_timeline") or extracted.get("timeline")
        if metric_key == "decision_making_authority":
            actual_val = extracted.get("decision_authority")

        if gt_unknown:
            unknown_n += 1
            stayed_unknown = _is_unknown(actual_val)
            missing_detection[metric_key] = stayed_unknown
            if stayed_unknown:
                unknown_ok += 1
            else:
                hallucinated.append(metric_key)
        else:
            known_n += 1
            if ok:
                known_ok += 1

    evidence = extracted.get("evidence") or []
    evidence_valid = True
    if evidence:
        quotes = [str(item.get("quote") or "") for item in evidence if isinstance(item, dict)]
        evidence_valid = any(q.strip() for q in quotes)

    return {
        "per_field": mapping,
        "known_correct": known_ok,
        "known_total": known_n,
        "unknown_correct": unknown_ok,
        "unknown_total": unknown_n,
        "hallucinated_fields": hallucinated,
        "missing_field_detection": missing_detection,
        "evidence_valid": evidence_valid,
        "overall_known": (known_ok / known_n) if known_n else None,
        "overall_unknown": (unknown_ok / unknown_n) if unknown_n else None,
    }
