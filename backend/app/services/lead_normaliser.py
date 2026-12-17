"""Normalise Instagram-style and website-style payloads into a common lead."""

from __future__ import annotations

from datetime import datetime, timezone

from app.schemas.lead import LeadSource, NormalisedLead
from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalise_instagram(payload: InstagramWebhookPayload) -> NormalisedLead:
    received = payload.timestamp or _utcnow()
    if payload.event_type == "dm":
        return NormalisedLead(
            external_event_id=payload.event_id,
            source=LeadSource.INSTAGRAM,
            source_identity=payload.sender_id or "unknown",
            customer_name=None,
            email=None,
            phone=None,
            instagram_username=payload.username,
            company=None,
            location=None,
            original_message=payload.text or "",
            received_at=received,
            conversation_context=list(payload.thread_messages),
            source_event_type="dm",
            raw_payload=payload.model_dump(mode="json"),
        )
    if payload.event_type == "comment":
        return NormalisedLead(
            external_event_id=payload.event_id,
            source=LeadSource.INSTAGRAM,
            source_identity=payload.commenter_id or "unknown",
            customer_name=None,
            email=None,
            phone=None,
            instagram_username=payload.username,
            company=None,
            location=None,
            original_message=payload.comment_text or "",
            received_at=received,
            conversation_context=[],
            source_event_type="comment",
            raw_payload=payload.model_dump(mode="json"),
        )
    # lead_form — only use fields actually present; never invent
    return NormalisedLead(
        external_event_id=payload.event_id,
        source=LeadSource.INSTAGRAM,
        source_identity=payload.leadgen_id or payload.event_id,
        customer_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        instagram_username=payload.username,
        company=payload.company,
        location=payload.city,
        original_message=payload.message or "",
        received_at=received,
        conversation_context=[],
        source_event_type="lead_form",
        raw_payload=payload.model_dump(mode="json"),
    )


def normalise_website(payload: WebsiteEnquiryPayload) -> NormalisedLead:
    received = payload.submitted_at or _utcnow()
    return NormalisedLead(
        external_event_id=payload.submission_id,
        source=LeadSource.WEBSITE,
        source_identity=payload.submission_id,
        customer_name=payload.name,
        email=payload.email,
        phone=payload.phone,
        instagram_username=None,
        company=payload.company,
        location=payload.location,
        original_message=payload.message,
        received_at=received,
        conversation_context=list(payload.prior_messages),
        source_event_type=payload.form_name or "website_enquiry",
        raw_payload=payload.model_dump(mode="json"),
    )
