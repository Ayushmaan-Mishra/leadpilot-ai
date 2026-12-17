"""Sanitised audit logging — separate from operational CRM field storage."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.crm import AuditLog
from app.services.logging_utils import mask_mapping, mask_text


def write_audit(
    db: Session,
    *,
    correlation_id: str,
    event_type: str,
    summary: str,
    lead_id: int | None = None,
    webhook_event_id: int | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditLog:
    safe_payload = mask_mapping(payload) if payload else None
    entry = AuditLog(
        correlation_id=correlation_id,
        lead_id=lead_id,
        webhook_event_id=webhook_event_id,
        event_type=event_type,
        summary=mask_text(summary),
        payload_json=safe_payload,
    )
    db.add(entry)
    return entry
