"""Mask contact details in evaluation artifacts. Never log API keys."""

from __future__ import annotations

from typing import Any

from app.services.logging_utils import mask_email, mask_phone, mask_text


SENSITIVE_KEYS = {
    "email",
    "phone",
    "customer_name",
    "name",
    "full_name",
    "text",
    "message",
    "comment_text",
    "original_enquiry",
    "business_requirement",
    "justification",
}


def sanitize_value(key: str, value: Any) -> Any:
    if value is None:
        return None
    lk = key.lower()
    if lk in {"email"} and isinstance(value, str):
        return mask_email(value)
    if lk in {"phone"} and isinstance(value, str):
        return mask_phone(value)
    if isinstance(value, str) and lk in SENSITIVE_KEYS:
        return mask_text(value)
    if isinstance(value, dict):
        return sanitize_mapping(value)
    if isinstance(value, list):
        return [sanitize_value(key, v) for v in value]
    return value


def sanitize_mapping(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in {"api_key", "gemini_api_key", "authorization", "credentials"}:
            out[k] = "***redacted***"
            continue
        out[k] = sanitize_value(k, v)
    return out
