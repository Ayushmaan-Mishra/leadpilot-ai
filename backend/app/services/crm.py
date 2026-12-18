"""CRM persistence, idempotency, merge, activities, reviews, and errors."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.domain.enums import (
    ActionStatus,
    BookingStatus,
    DeliveryStatus,
    ErrorCategory,
    ErrorResolution,
    IdentityType,
    LeadStatus,
    ReviewPriority,
    ReviewStatus,
    RoutingDecision,
    ScoreLabel,
    WebhookEventStatus,
)
from app.models.crm import (
    Conversation,
    ErrorQueueItem,
    HumanReviewItem,
    Lead,
    LeadActivity,
    LeadIdentity,
    Message,
    QualificationRecord,
    ScoreHistory,
    WebhookEvent,
)
from app.models.phase4 import Booking, OutboundAction
from app.schemas.lead import NormalisedLead
from app.schemas.qualification import QualificationExtraction
from app.services.audit import write_audit
from app.services.identity import (
    collect_identities,
    normalise_email,
    normalise_phone,
    resolve_identity,
)
from app.services.logging_utils import mask_text
from app.services.scoring import ScoreResult
from app.services.status_machine import InvalidStatusTransition, assert_transition


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_correlation_id() -> str:
    return str(uuid.uuid4())


def payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _merge_str(existing: str | None, incoming: str | None) -> str | None:
    if incoming is None or (isinstance(incoming, str) and not incoming.strip()):
        return existing
    return incoming


def add_activity(
    db: Session,
    lead_id: int,
    *,
    activity_type: str,
    summary: str,
    details: dict[str, Any] | None = None,
    actor: str = "system",
    correlation_id: str | None = None,
) -> LeadActivity:
    row = LeadActivity(
        lead_id=lead_id,
        activity_type=activity_type,
        summary=summary,
        details_json=details,
        actor=actor,
        correlation_id=correlation_id,
    )
    db.add(row)
    return row


def transition_lead_status(
    db: Session,
    lead: Lead,
    new_status: LeadStatus | str,
    *,
    actor: str = "system",
    correlation_id: str | None = None,
    reason: str | None = None,
) -> Lead:
    target = assert_transition(lead.status, new_status)
    if lead.status == target.value:
        return lead
    previous = lead.status
    lead.status = target.value
    lead.updated_at = utcnow()
    add_activity(
        db,
        lead.id,
        activity_type="status_transition",
        summary=f"Status {previous} → {target.value}",
        details={"from": previous, "to": target.value, "reason": reason},
        actor=actor,
        correlation_id=correlation_id,
    )
    write_audit(
        db,
        correlation_id=correlation_id or new_correlation_id(),
        event_type="status_transition",
        summary=f"Lead {lead.id} {previous} → {target.value}",
        lead_id=lead.id,
        payload={"from": previous, "to": target.value, "reason": reason, "actor": actor},
    )
    return lead


def create_review(
    db: Session,
    lead_id: int,
    *,
    reason: str,
    priority: ReviewPriority = ReviewPriority.MEDIUM,
    correlation_id: str | None = None,
    assigned_owner: str | None = None,
) -> HumanReviewItem:
    item = HumanReviewItem(
        lead_id=lead_id,
        reason=reason,
        priority=priority.value,
        status=ReviewStatus.OPEN.value,
        assigned_owner=assigned_owner,
        resolution_history_json=[],
        correlation_id=correlation_id,
    )
    db.add(item)
    add_activity(
        db,
        lead_id,
        activity_type="human_review_created",
        summary=f"Human review opened: {reason}",
        details={"priority": priority.value},
        correlation_id=correlation_id,
    )
    return item


def enqueue_error(
    db: Session,
    *,
    failed_stage: str,
    error_category: ErrorCategory,
    error_message: str,
    lead_id: int | None = None,
    webhook_event_id: int | None = None,
    correlation_id: str | None = None,
    retry_eligible: bool = True,
    max_retries: int = 3,
    details: dict[str, Any] | None = None,
) -> ErrorQueueItem:
    # Rate limits: not continuously retried
    if error_category == ErrorCategory.LLM_RATE_LIMIT:
        retry_eligible = False
        max_retries = 0

    next_retry = None
    if retry_eligible:
        next_retry = utcnow() + timedelta(seconds=2)

    item = ErrorQueueItem(
        lead_id=lead_id,
        webhook_event_id=webhook_event_id,
        correlation_id=correlation_id,
        failed_stage=failed_stage,
        error_category=error_category.value,
        error_message=mask_text(error_message),
        retry_count=0,
        max_retries=max_retries,
        retry_eligible=retry_eligible,
        next_retry_at=next_retry,
        resolution_status=ErrorResolution.OPEN.value,
        details_json=details,
    )
    db.add(item)
    write_audit(
        db,
        correlation_id=correlation_id or new_correlation_id(),
        event_type="error_enqueued",
        summary=f"Error at {failed_stage}: {error_category.value}",
        lead_id=lead_id,
        webhook_event_id=webhook_event_id,
        payload={"category": error_category.value, "message": mask_text(error_message)},
    )
    return item


def begin_or_get_webhook_event(
    db: Session,
    *,
    source: str,
    external_event_id: str,
    payload: dict[str, Any],
    correlation_id: str | None = None,
) -> tuple[WebhookEvent, bool, str | None]:
    """Return (event, is_duplicate_completed, conflict_reason).

    Uses DB uniqueness on (source, external_event_id).
    """
    digest = payload_hash(payload)
    correlation_id = correlation_id or new_correlation_id()

    existing = db.scalar(
        select(WebhookEvent).where(
            WebhookEvent.source == source,
            WebhookEvent.external_event_id == external_event_id,
        )
    )
    if existing is not None:
        if existing.payload_hash != digest:
            existing.status = WebhookEventStatus.CONFLICT.value
            existing.error_message = "Reused event ID with conflicting payload"
            write_audit(
                db,
                correlation_id=existing.correlation_id,
                event_type="idempotency_conflict",
                summary="Webhook event ID reused with different payload",
                lead_id=existing.lead_id,
                webhook_event_id=existing.id,
                payload={"source": source, "external_event_id": external_event_id},
            )
            db.commit()
            return existing, False, "Reused event ID with conflicting payload"

        if existing.status == WebhookEventStatus.COMPLETED.value:
            return existing, True, None

        if existing.status == WebhookEventStatus.PROCESSING.value:
            # Concurrent duplicate — return existing processing record
            return existing, False, None

        # Failed — allow controlled recovery by resetting to processing
        if existing.status == WebhookEventStatus.FAILED.value:
            existing.status = WebhookEventStatus.PROCESSING.value
            existing.correlation_id = correlation_id
            existing.error_message = None
            existing.updated_at = utcnow()
            db.commit()
            return existing, False, None

        return existing, False, None

    event = WebhookEvent(
        source=source,
        external_event_id=external_event_id,
        payload_hash=digest,
        payload_json=payload,
        status=WebhookEventStatus.PROCESSING.value,
        correlation_id=correlation_id,
    )
    db.add(event)
    try:
        db.commit()
        db.refresh(event)
    except IntegrityError:
        db.rollback()
        # Concurrent insert won the race
        existing = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.source == source,
                WebhookEvent.external_event_id == external_event_id,
            )
        )
        if existing is None:
            raise
        if existing.status == WebhookEventStatus.COMPLETED.value:
            return existing, True, None
        return existing, False, None

    write_audit(
        db,
        correlation_id=event.correlation_id,
        event_type="incoming_event",
        summary=f"Webhook received {source}/{external_event_id}",
        webhook_event_id=event.id,
        payload={"source": source, "external_event_id": external_event_id},
    )
    db.commit()
    return event, False, None


def _attach_identities(db: Session, lead: Lead, normalised: NormalisedLead, source: str) -> None:
    for itype, ivalue in collect_identities(normalised):
        exists = db.scalar(
            select(LeadIdentity).where(
                LeadIdentity.identity_type == itype,
                LeadIdentity.identity_value == ivalue,
            )
        )
        if exists and exists.lead_id != lead.id:
            continue  # conflict handled elsewhere
        if exists is None:
            db.add(
                LeadIdentity(
                    lead_id=lead.id,
                    identity_type=itype,
                    identity_value=ivalue,
                    source=source,
                    verified=True,
                )
            )


def create_or_merge_lead(
    db: Session,
    normalised: NormalisedLead,
    *,
    correlation_id: str,
    match_lead: Lead | None = None,
) -> Lead:
    now = utcnow()
    if match_lead is None:
        lead = Lead(
            public_id=str(uuid.uuid4()),
            primary_source=normalised.source.value,
            sources_json=[normalised.source.value],
            customer_name=normalised.customer_name,
            email=normalised.email,
            email_normalised=normalise_email(normalised.email),
            phone=normalised.phone,
            phone_normalised=normalise_phone(normalised.phone),
            instagram_user_id=(
                normalised.source_identity
                if normalised.source.value == "instagram" and normalised.source_event_type in {"dm", "comment"}
                else None
            ),
            instagram_username=normalised.instagram_username,
            company=normalised.company,
            location=normalised.location,
            original_enquiry=normalised.original_message,
            status=LeadStatus.NEW.value,
            last_interaction_at=now,
        )
        db.add(lead)
        db.flush()
        _attach_identities(db, lead, normalised, normalised.source.value)
        add_activity(
            db,
            lead.id,
            activity_type="lead_created",
            summary=f"Lead created from {normalised.source.value}",
            correlation_id=correlation_id,
        )
        # Conversation + inbound message
        convo = Conversation(lead_id=lead.id, channel=normalised.source.value)
        db.add(convo)
        db.flush()
        db.add(
            Message(
                conversation_id=convo.id,
                lead_id=lead.id,
                direction="inbound",
                body=normalised.original_message,
                simulated=True,
                metadata_json={"external_event_id": normalised.external_event_id},
            )
        )
        write_audit(
            db,
            correlation_id=correlation_id,
            event_type="lead_created",
            summary=f"Created lead {lead.public_id}",
            lead_id=lead.id,
            payload={"source": normalised.source.value},
        )
        return lead

    # Merge into existing — never overwrite verified values with null
    lead = match_lead
    sources = list(lead.sources_json or [])
    if normalised.source.value not in sources:
        sources.append(normalised.source.value)
        lead.sources_json = sources
    lead.customer_name = _merge_str(lead.customer_name, normalised.customer_name)
    lead.email = _merge_str(lead.email, normalised.email)
    lead.email_normalised = normalise_email(lead.email) or lead.email_normalised
    lead.phone = _merge_str(lead.phone, normalised.phone)
    lead.phone_normalised = normalise_phone(lead.phone) or lead.phone_normalised
    lead.instagram_username = _merge_str(lead.instagram_username, normalised.instagram_username)
    if normalised.source.value == "instagram" and normalised.source_event_type in {"dm", "comment"}:
        lead.instagram_user_id = _merge_str(lead.instagram_user_id, normalised.source_identity)
    lead.company = _merge_str(lead.company, normalised.company)
    lead.location = _merge_str(lead.location, normalised.location)
    # Preserve original enquiry; append new message to conversation
    lead.last_interaction_at = now
    lead.updated_at = now
    _attach_identities(db, lead, normalised, normalised.source.value)

    convo = db.scalar(select(Conversation).where(Conversation.lead_id == lead.id).limit(1))
    if convo is None:
        convo = Conversation(lead_id=lead.id, channel=normalised.source.value)
        db.add(convo)
        db.flush()
    db.add(
        Message(
            conversation_id=convo.id,
            lead_id=lead.id,
            direction="inbound",
            body=normalised.original_message,
            simulated=True,
            metadata_json={"external_event_id": normalised.external_event_id, "merged": True},
        )
    )
    add_activity(
        db,
        lead.id,
        activity_type="lead_merged",
        summary=f"Merged {normalised.source.value} event into existing lead",
        details={"external_event_id": normalised.external_event_id},
        correlation_id=correlation_id,
    )
    write_audit(
        db,
        correlation_id=correlation_id,
        event_type="deduplication_merge",
        summary=f"Merged source {normalised.source.value} into lead {lead.id}",
        lead_id=lead.id,
        payload={"sources": lead.sources_json, "external_event_id": normalised.external_event_id},
    )
    return lead


def apply_qualification_to_lead(
    db: Session,
    lead: Lead,
    extraction: QualificationExtraction | None,
    *,
    webhook_event_id: int | None,
    correlation_id: str,
    prompt_version: str | None,
    model_name: str | None,
    outcome: str | None,
    automation_confidence: float | None,
    model_confidence: float | None,
    latency_ms: float | None,
    token_usage: dict[str, Any] | None,
    api_call_count: int,
    success: bool,
    failure_reason: str | None,
) -> QualificationRecord:
    if extraction is not None:
        # Overlay non-null extracted contact fields without wiping verified values
        lead.customer_name = _merge_str(lead.customer_name, extraction.customer_name)
        lead.email = _merge_str(lead.email, extraction.email)
        lead.email_normalised = normalise_email(lead.email) or lead.email_normalised
        lead.phone = _merge_str(lead.phone, extraction.phone)
        lead.phone_normalised = normalise_phone(lead.phone) or lead.phone_normalised
        lead.instagram_username = _merge_str(lead.instagram_username, extraction.instagram_username)
        lead.company = _merge_str(lead.company, extraction.company)
        lead.location = _merge_str(lead.location, extraction.location)
        lead.extracted_fields_json = extraction.model_dump(mode="json")
        lead.evidence_json = [e.model_dump() for e in extraction.evidence]
        from app.schemas.lead import LeadSource, NormalisedLead as NL

        source = (
            LeadSource(lead.primary_source)
            if lead.primary_source in {"instagram", "website"}
            else LeadSource.WEBSITE
        )
        pseudo = NL(
            external_event_id="qual",
            source=source,
            source_identity=lead.instagram_user_id or str(lead.id),
            customer_name=lead.customer_name,
            email=lead.email,
            phone=lead.phone,
            instagram_username=lead.instagram_username,
            company=lead.company,
            location=lead.location,
            original_message=lead.original_enquiry or "",
            received_at=utcnow(),
            source_event_type="qualification",
        )
        _attach_identities(db, lead, pseudo, lead.primary_source)

    record = QualificationRecord(
        lead_id=lead.id,
        webhook_event_id=webhook_event_id,
        correlation_id=correlation_id,
        prompt_version=prompt_version,
        model_name=model_name,
        extraction_json=extraction.model_dump(mode="json") if extraction else None,
        outcome=outcome,
        automation_confidence=automation_confidence,
        model_confidence=model_confidence,
        latency_ms=latency_ms,
        token_usage_json=token_usage,
        api_call_count=api_call_count,
        success=success,
        failure_reason=failure_reason,
    )
    db.add(record)
    add_activity(
        db,
        lead.id,
        activity_type="qualification",
        summary="Qualification succeeded" if success else f"Qualification failed: {failure_reason}",
        details={
            "prompt_version": prompt_version,
            "model_name": model_name,
            "api_call_count": api_call_count,
        },
        correlation_id=correlation_id,
    )
    write_audit(
        db,
        correlation_id=correlation_id,
        event_type="qualification_attempt",
        summary="Qualification attempt recorded",
        lead_id=lead.id,
        webhook_event_id=webhook_event_id,
        payload={
            "success": success,
            "model_name": model_name,
            "prompt_version": prompt_version,
            "token_usage": token_usage,
            "latency_ms": latency_ms,
            "extraction": extraction.model_dump(mode="json") if extraction else None,
            "failure_reason": failure_reason,
        },
    )
    return record


def apply_score_to_lead(
    db: Session,
    lead: Lead,
    score: ScoreResult,
    *,
    correlation_id: str,
    actor: str = "system",
) -> ScoreHistory:
    lead.numerical_score = score.numerical_score
    lead.score_label = score.score_label.value
    lead.score_reason = score.reason
    lead.confidence = score.confidence
    lead.signals_json = score.signals_dict()
    lead.evidence_json = score.evidence
    lead.routing_decision = score.routing_decision.value
    lead.scoring_unavailable = score.scoring_unavailable
    lead.updated_at = utcnow()

    history = ScoreHistory(
        lead_id=lead.id,
        numerical_score=score.numerical_score,
        score_label=score.score_label.value,
        reason=score.reason,
        signals_json=score.signals_dict(),
        evidence_json=score.evidence,
        confidence=score.confidence,
        rubric_version=score.rubric_version,
        routing_decision=score.routing_decision.value,
        overrides_json=score.overrides,
        actor=actor,
    )
    db.add(history)
    add_activity(
        db,
        lead.id,
        activity_type="scored",
        summary=f"Scored {score.score_label.value} ({score.numerical_score:.0f})",
        details={"routing": score.routing_decision.value, "overrides": score.overrides},
        correlation_id=correlation_id,
        actor=actor,
    )
    write_audit(
        db,
        correlation_id=correlation_id,
        event_type="scoring_decision",
        summary=f"Score {score.score_label.value} {score.numerical_score:.0f}",
        lead_id=lead.id,
        payload={
            "score": score.numerical_score,
            "label": score.score_label.value,
            "routing": score.routing_decision.value,
            "confidence": score.confidence,
            "rubric_version": score.rubric_version,
            "overrides": score.overrides,
            "signals": score.signals_dict(),
        },
    )
    return history


def mark_opted_out(db: Session, lead: Lead, *, correlation_id: str, reason: str = "opt-out") -> Lead:
    lead.opted_out = True
    if lead.status != LeadStatus.OPTED_OUT.value:
        try:
            transition_lead_status(
                db,
                lead,
                LeadStatus.OPTED_OUT,
                correlation_id=correlation_id,
                reason=reason,
            )
        except InvalidStatusTransition:
            # Force terminal opt-out with audit even from terminal-ish states
            previous = lead.status
            lead.status = LeadStatus.OPTED_OUT.value
            add_activity(
                db,
                lead.id,
                activity_type="status_transition",
                summary=f"Forced opt-out from {previous}",
                correlation_id=correlation_id,
            )
    add_activity(
        db,
        lead.id,
        activity_type="opt_out",
        summary="Lead opted out — automated messaging suppressed",
        correlation_id=correlation_id,
    )
    from app.services.audit import write_audit

    write_audit(
        db,
        correlation_id=correlation_id,
        event_type="opt_out_suppressed",
        summary="Opt-out recorded; automated outreach suppressed",
        lead_id=lead.id,
        payload={"reason": reason, "routing": "suppress_opted_out"},
    )
    return lead


def complete_webhook_event(
    db: Session,
    event: WebhookEvent,
    *,
    lead_id: int | None,
    result: dict[str, Any],
    gemini_calls: int,
) -> WebhookEvent:
    event.status = WebhookEventStatus.COMPLETED.value
    event.lead_id = lead_id
    event.result_json = result
    event.gemini_calls = gemini_calls
    event.completed_at = utcnow()
    event.updated_at = utcnow()
    return event


def fail_webhook_event(
    db: Session,
    event: WebhookEvent,
    *,
    error_message: str,
    lead_id: int | None = None,
) -> WebhookEvent:
    event.status = WebhookEventStatus.FAILED.value
    event.error_message = mask_text(error_message)
    if lead_id is not None:
        event.lead_id = lead_id
    event.updated_at = utcnow()
    return event


def lead_to_dict(lead: Lead) -> dict[str, Any]:
    return {
        "id": lead.id,
        "public_id": lead.public_id,
        "primary_source": lead.primary_source,
        "sources": lead.sources_json,
        "customer_name": lead.customer_name,
        "email": lead.email,
        "phone": lead.phone,
        "instagram_user_id": lead.instagram_user_id,
        "instagram_username": lead.instagram_username,
        "company": lead.company,
        "location": lead.location,
        "original_enquiry": lead.original_enquiry,
        "extracted_fields": lead.extracted_fields_json,
        "numerical_score": lead.numerical_score,
        "score_label": lead.score_label,
        "score_reason": lead.score_reason,
        "confidence": lead.confidence,
        "signals": lead.signals_json,
        "evidence": lead.evidence_json,
        "status": lead.status,
        "owner": lead.owner,
        "routing_decision": lead.routing_decision,
        "opted_out": lead.opted_out,
        "scoring_unavailable": lead.scoring_unavailable,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
        "updated_at": lead.updated_at.isoformat() if lead.updated_at else None,
        "last_interaction_at": lead.last_interaction_at.isoformat()
        if lead.last_interaction_at
        else None,
    }


_FUNNEL_STATUSES = (
    LeadStatus.NEW,
    LeadStatus.QUALIFYING,
    LeadStatus.AWAITING_CLARIFICATION,
    LeadStatus.SCORED,
    LeadStatus.FOLLOW_UP_SENT,
    LeadStatus.BOOKING_PENDING,
    LeadStatus.MEETING_BOOKED,
    LeadStatus.HUMAN_REVIEW,
    LeadStatus.PARKED,
    LeadStatus.CLOSED,
)


def _score_bucket_count(by_score: dict[Any, int], label: str) -> int:
    return int(by_score.get(label, 0) or 0)


def crm_stats(db: Session) -> dict[str, Any]:
    total = db.scalar(select(func.count()).select_from(Lead)) or 0
    by_status = dict(
        db.execute(select(Lead.status, func.count()).group_by(Lead.status)).all()
    )
    by_score = dict(
        db.execute(select(Lead.score_label, func.count()).group_by(Lead.score_label)).all()
    )
    open_reviews = db.scalar(
        select(func.count()).select_from(HumanReviewItem).where(
            HumanReviewItem.status == ReviewStatus.OPEN.value
        )
    ) or 0
    open_errors = db.scalar(
        select(func.count()).select_from(ErrorQueueItem).where(
            ErrorQueueItem.resolution_status == ErrorResolution.OPEN.value
        )
    ) or 0

    hot_leads = _score_bucket_count(by_score, ScoreLabel.HOT.value)
    warm_leads = _score_bucket_count(by_score, ScoreLabel.WARM.value)
    cold_leads = _score_bucket_count(by_score, ScoreLabel.COLD.value)

    meetings_booked = db.scalar(
        select(func.count(func.distinct(Lead.id)))
        .select_from(Lead)
        .outerjoin(Booking, Booking.lead_id == Lead.id)
        .where(
            (Lead.status == LeadStatus.MEETING_BOOKED.value)
            | (Booking.status == BookingStatus.CONFIRMED.value)
        )
    ) or 0

    outbound_rows = db.scalars(select(Message).where(Message.direction == "outbound")).all()
    messages_delivered = sum(
        1
        for m in outbound_rows
        if (m.metadata_json or {}).get("delivery_status", DeliveryStatus.SENT_SIMULATED.value)
        != DeliveryStatus.FAILED.value
    )

    action_outcomes = dict(
        db.execute(select(OutboundAction.status, func.count()).group_by(OutboundAction.status)).all()
    )
    actions_completed = int(action_outcomes.get(ActionStatus.COMPLETED.value, 0) or 0)
    actions_failed = int(action_outcomes.get(ActionStatus.FAILED.value, 0) or 0)
    actions_pending = int(action_outcomes.get(ActionStatus.PENDING.value, 0) or 0) + int(
        action_outcomes.get(ActionStatus.PROCESSING.value, 0) or 0
    )
    actions_suppressed = int(action_outcomes.get(ActionStatus.SUPPRESSED.value, 0) or 0)

    by_source = dict(
        db.execute(select(Lead.primary_source, func.count()).group_by(Lead.primary_source)).all()
    )

    today = utcnow().date()
    window_start = today - timedelta(days=13)
    day_counts: dict[str, int] = {
        (window_start + timedelta(days=i)).isoformat(): 0 for i in range(14)
    }
    for day_val, cnt in db.execute(
        select(func.date(Lead.created_at), func.count())
        .where(func.date(Lead.created_at) >= window_start.isoformat())
        .group_by(func.date(Lead.created_at))
    ).all():
        if day_val is not None:
            day_counts[str(day_val)] = int(cnt)

    activity_by_day = [{"date": d, "count": day_counts[d]} for d in sorted(day_counts.keys())]

    funnel: dict[str, int] = {
        s.value: int(by_status.get(s.value, 0) or 0) for s in _FUNNEL_STATUSES
    }
    for status, cnt in by_status.items():
        if status not in funnel:
            funnel[status] = int(cnt)

    recent_lead_rows = db.scalars(
        select(Lead).order_by(Lead.created_at.desc()).limit(8)
    ).all()
    recent_activity_rows = db.scalars(
        select(LeadActivity).order_by(LeadActivity.created_at.desc()).limit(12)
    ).all()

    return {
        "leads_total": total,
        "by_status": by_status,
        "by_score_label": by_score,
        "open_reviews": open_reviews,
        "open_errors": open_errors,
        "hot_leads": hot_leads,
        "warm_leads": warm_leads,
        "cold_leads": cold_leads,
        "meetings_booked": meetings_booked,
        "messages_delivered": messages_delivered,
        "actions_completed": actions_completed,
        "actions_failed": actions_failed,
        "actions_pending": actions_pending,
        "actions_suppressed": actions_suppressed,
        "by_source": by_source,
        "activity_by_day": activity_by_day,
        "funnel": funnel,
        "action_outcomes": action_outcomes,
        "recent_leads": [lead_to_dict(r) for r in recent_lead_rows],
        "recent_activities": [
            {
                "id": r.id,
                "lead_id": r.lead_id,
                "activity_type": r.activity_type,
                "summary": r.summary,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in recent_activity_rows
        ],
    }


def list_conversation_leads(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Leads that have at least one message, ordered by most recent message."""
    ranked = (
        select(
            Message.lead_id,
            func.max(Message.created_at).label("last_message_at"),
            func.count(Message.id).label("message_count"),
        )
        .group_by(Message.lead_id)
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.lead_id, ranked.c.last_message_at, ranked.c.message_count)
        .order_by(ranked.c.last_message_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()

    items: list[dict[str, Any]] = []
    for lead_id, last_at, msg_count in rows:
        lead = db.get(Lead, lead_id)
        if lead is None:
            continue
        last_msg = db.scalar(
            select(Message)
            .where(Message.lead_id == lead_id)
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        preview = ""
        if last_msg and last_msg.body:
            preview = last_msg.body[:200] + ("..." if len(last_msg.body) > 200 else "")
        items.append(
            {
                "lead_id": lead.id,
                "customer_name": lead.customer_name,
                "company": lead.company,
                "score_label": lead.score_label,
                "status": lead.status,
                "primary_source": lead.primary_source,
                "opted_out": lead.opted_out,
                "last_message_preview": preview,
                "last_message_at": last_at.isoformat() if last_at else None,
                "message_count": int(msg_count),
            }
        )
    return {"items": items, "limit": limit, "offset": offset}
