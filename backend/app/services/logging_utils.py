"""PII masking helpers for application logs."""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s\-()]{7,}\d)")


def mask_email(value: str | None) -> str | None:
    if not value:
        return value
    parts = value.split("@", 1)
    if len(parts) != 2:
        return "***"
    local, domain = parts
    keep = local[:1] if local else "*"
    return f"{keep}***@{domain}"


def mask_phone(value: str | None) -> str | None:
    if not value:
        return value
    digits = re.sub(r"\D", "", value)
    if len(digits) <= 4:
        return "***"
    return f"***{digits[-4:]}"


def mask_text(text: str) -> str:
    masked = EMAIL_RE.sub(lambda m: mask_email(m.group(0)) or "***", text)
    masked = PHONE_RE.sub(lambda m: mask_phone(m.group(0)) or "***", masked)
    return masked


def mask_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-copied mapping with common PII fields masked."""
    out: dict[str, Any] = {}
    for key, value in data.items():
        lowered = key.lower()
        if isinstance(value, str):
            if "email" in lowered:
                out[key] = mask_email(value)
            elif "phone" in lowered or "mobile" in lowered:
                out[key] = mask_phone(value)
            elif lowered in {"original_message", "message", "text", "comment_text"}:
                out[key] = mask_text(value)
            else:
                out[key] = mask_text(value) if ("@" in value or any(c.isdigit() for c in value)) else value
        elif isinstance(value, dict):
            out[key] = mask_mapping(value)
        elif isinstance(value, list):
            out[key] = [
                mask_mapping(item) if isinstance(item, dict) else (mask_text(item) if isinstance(item, str) else item)
                for item in value
            ]
        else:
            out[key] = value
    return out
