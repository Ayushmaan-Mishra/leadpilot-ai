"""Deterministic action execution engine — Gemini never executes external actions."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enums import (
    ActionStatus,
    ActionType,
    BookingStatus,
    ConversationPhase,
    ErrorCategory,
    LeadStatus,
    ReviewPriority,
    RoutingDecision,
    SlotStatus,
)
from app.models.crm import HumanReviewItem, Lead
from app.models.phase4 import Booking, LeadConversationState, OutboundAction
from app.services.audit import write_audit
from app.services.calendar import get_calendar_provider
from app.services.crm import (
    add_activity,
    create_review,
    enqueue_error,
    mark_opted_out,
    new_correlation_id,
    transition_lead_status,
    utcnow,
)
from app.services.messaging import get_messaging_provider
from app.services.rate_limits import (
    RateLimitDecision,
    outreach_limit,
    release_consumption,
    transactional_limit,
    warm_followup_limit,
)
from app.services.status_machine import InvalidStatusTransition, allows_automated_outbound
from app.services.templates import render_template

logger = logging.getLogger(__name__)


def _get_or_create_state(db: Session, lead_id: int) -> LeadConversationState:
    state = db.scalar(
        select(LeadConversationState).where(LeadConversationState.lead_id == lead_id)
    )
    if state is None:
        state = LeadConversationState(lead_id=lead_id, phase=ConversationPhase.IDLE.value)
        db.add(state)
        db.flush()
    return state


def _reserve(limiter, db: Session, lead_id: int) -> RateLimitDecision:
    """Reserve quota before send. Caller must release_consumption on failure."""
    return limiter(db, lead_id, consume=True)


def _release_reserved(db: Session, lead_id: int, *counter_types: str) -> None:
    for counter_type in counter_types:
        release_consumption(db, lead_id, counter_type)


def _detect_language(lead: Lead) -> str:
    text = (lead.original_enquiry or "").lower()
    if any("\u0900" <= ch <= "\u097F" for ch in (lead.original_enquiry or "")):
        return "hi"
    if any(tok in text.split() for tok in ("hai", "chahiye", "karna", "aapko")):
        return "hinglish"
    return "en"


def eligibility_check(
    db: Session,
    lead: Lead,
    action_type: str,
    *,
    sensitive: bool = False,
) -> tuple[bool, str | None]:
    if lead.opted_out or lead.status == LeadStatus.OPTED_OUT.value:
        return False, "opted_out"
    if not allows_automated_outbound(lead.status, opted_out=lead.opted_out):
        if action_type not in {ActionType.HUMAN_REVIEW.value, ActionType.PARK.value, ActionType.SUPPRESS_COMMUNICATION.value}:
            if lead.status in {LeadStatus.HUMAN_REVIEW.value, LeadStatus.ERROR.value, LeadStatus.CLOSED.value}:
                if action_type in {
                    ActionType.SEND_FOLLOW_UP.value,
                    ActionType.ASK_CLARIFICATION.value,
                    ActionType.NURTURE.value,
                    ActionType.BOOK_MEETING.value,
                    ActionType.SLOT_OFFER.value,
                }:
                    return False, f"status_blocks_outbound:{lead.status}"
    if sensitive and action_type in {
        ActionType.SEND_FOLLOW_UP.value,
        ActionType.ASK_CLARIFICATION.value,
        ActionType.NURTURE.value,
        ActionType.BOOK_MEETING.value,
        ActionType.SLOT_OFFER.value,
        ActionType.BOOKING_CONFIRM.value,
    }:
        return False, "sensitive_case_blocks_outbound"
    if lead.confidence is not None and lead.confidence < get_settings().automation_confidence_threshold:
        if action_type in {
            ActionType.SEND_FOLLOW_UP.value,
            ActionType.NURTURE.value,
            ActionType.BOOK_MEETING.value,
        }:
            return False, "low_confidence"
    return True, None


def enqueue_action(
    db: Session,
    *,
    lead_id: int,
    action_type: str,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
    webhook_event_id: int | None = None,
    correlation_id: str | None = None,
) -> OutboundAction:
    existing = db.scalar(
        select(OutboundAction).where(OutboundAction.idempotency_key == idempotency_key)
    )
    if existing:
        return existing
    action = OutboundAction(
        lead_id=lead_id,
        webhook_event_id=webhook_event_id,
        correlation_id=correlation_id or new_correlation_id(),
        action_type=action_type,
        idempotency_key=idempotency_key,
        payload_json=payload or {},
        status=ActionStatus.PENDING.value,
        max_retries=get_settings().action_max_retries,
    )
    db.add(action)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(OutboundAction).where(OutboundAction.idempotency_key == idempotency_key)
        )
        if existing:
            return existing
        raise
    return action


def _suppress(action: OutboundAction, reason: str) -> dict[str, Any]:
    action.status = ActionStatus.SUPPRESSED.value
    action.suppression_reason = reason
    action.updated_at = utcnow()
    return {"status": "suppressed", "reason": reason, "action_id": action.id}


def _service_label(lead: Lead) -> str | None:
    fields = lead.extracted_fields_json or {}
    return fields.get("requested_service") or fields.get("business_requirement")


def execute_action(db: Session, action: OutboundAction, *, force: bool = False) -> dict[str, Any]:
    """Execute one outbound action with full policy checks. Idempotent when completed."""
    if action.status == ActionStatus.COMPLETED.value and not force:
        return {"status": "completed", "action_id": action.id, "replay": True, "result": action.result_json}

    lead = db.get(Lead, action.lead_id)
    if lead is None:
        action.status = ActionStatus.FAILED.value
        action.failure_reason = "lead_not_found"
        return {"status": "failed", "reason": "lead_not_found"}

    action.status = ActionStatus.PROCESSING.value
    action.attempt_count += 1
    action.updated_at = utcnow()
    db.flush()

    sensitive = lead.status == LeadStatus.HUMAN_REVIEW.value and action.action_type not in {
        ActionType.HUMAN_REVIEW.value,
        ActionType.HANDOVER_ACK.value,
        ActionType.SUPPRESS_COMMUNICATION.value,
        ActionType.PARK.value,
    }
    # Also check open sensitive reviews
    open_sensitive = db.scalar(
        select(HumanReviewItem).where(
            HumanReviewItem.lead_id == lead.id,
            HumanReviewItem.status == "open",
            HumanReviewItem.priority.in_(["critical", "high"]),
        )
    )
    if open_sensitive and "sensitive" in (open_sensitive.reason or "").lower():
        sensitive = True

    ok, reason = eligibility_check(db, lead, action.action_type, sensitive=sensitive)
    if not ok:
        result = _suppress(action, reason or "ineligible")
        add_activity(
            db,
            lead.id,
            activity_type="action_suppressed",
            summary=f"Suppressed {action.action_type}: {reason}",
            correlation_id=action.correlation_id,
        )
        write_audit(
            db,
            correlation_id=action.correlation_id or new_correlation_id(),
            event_type="action_suppressed",
            summary=f"{action.action_type} suppressed",
            lead_id=lead.id,
            payload={"reason": reason, "action_id": action.id},
        )
        return result

    try:
        result = _dispatch(db, lead, action)
        if isinstance(result, dict) and result.get("status") == "suppressed":
            return _suppress(action, result.get("reason") or "suppressed")
        action.status = ActionStatus.COMPLETED.value
        action.result_json = result
        action.delivery_reference = result.get("delivery_id")
        action.updated_at = utcnow()
        write_audit(
            db,
            correlation_id=action.correlation_id or new_correlation_id(),
            event_type="action_completed",
            summary=f"{action.action_type} completed",
            lead_id=lead.id,
            payload={"action_id": action.id, "result": result},
        )
        return {"status": "completed", "action_id": action.id, "result": result}
    except Exception as exc:  # noqa: BLE001
        action.status = ActionStatus.FAILED.value
        action.failure_reason = str(exc)[:500]
        action.next_retry_at = utcnow() + timedelta(seconds=min(300, 2**action.attempt_count))
        enqueue_error(
            db,
            failed_stage="action_execution",
            error_category=ErrorCategory.WORKFLOW,
            error_message=str(exc),
            lead_id=lead.id,
            webhook_event_id=action.webhook_event_id,
            correlation_id=action.correlation_id,
            retry_eligible=action.attempt_count < action.max_retries,
        )
        return {"status": "failed", "action_id": action.id, "error": str(exc)}


def _dispatch(db: Session, lead: Lead, action: OutboundAction) -> dict[str, Any]:
    at = action.action_type
    payload = action.payload_json or {}
    lang = payload.get("language") or _detect_language(lead)
    messaging = get_messaging_provider()
    state = _get_or_create_state(db, lead.id)

    if at == ActionType.SUPPRESS_COMMUNICATION.value:
        return {"suppressed": True, "reason": payload.get("reason", "policy")}

    if at == ActionType.PARK.value:
        try:
            transition_lead_status(
                db, lead, LeadStatus.PARKED, correlation_id=action.correlation_id, reason=payload.get("reason")
            )
        except InvalidStatusTransition:
            lead.status = LeadStatus.PARKED.value
        state.phase = ConversationPhase.PARKED.value
        return {"parked": True, "reason": payload.get("reason", "insufficient_justification")}

    if at == ActionType.HUMAN_REVIEW.value:
        create_review(
            db,
            lead.id,
            reason=payload.get("reason", "Human review required"),
            priority=ReviewPriority(payload.get("priority", "high")),
            correlation_id=action.correlation_id,
        )
        try:
            if lead.status not in {LeadStatus.HUMAN_REVIEW.value, LeadStatus.OPTED_OUT.value}:
                transition_lead_status(
                    db, lead, LeadStatus.HUMAN_REVIEW, correlation_id=action.correlation_id
                )
        except InvalidStatusTransition:
            lead.status = LeadStatus.HUMAN_REVIEW.value
        state.phase = ConversationPhase.HUMAN_HANDOVER.value
        # Optional acknowledgement — only if not opted out
        if not lead.opted_out:
            rl = _reserve(transactional_limit, db, lead.id)
            if rl.allowed:
                body, ver = render_template("handover_ack_v1", language=lang, name=lead.customer_name)
                delivery = messaging.send(
                    db,
                    lead_id=lead.id,
                    body=body,
                    channel=lead.primary_source,
                    template_id="handover_ack_v1",
                    idempotency_key=f"{action.idempotency_key}:ack",
                    metadata={"template_version": ver},
                )
                if delivery.status.value == "failed":
                    _release_reserved(db, lead.id, "transactional")
                    return {
                        "review_opened": True,
                        "delivery_id": delivery.delivery_id,
                        "ack_status": delivery.status.value,
                    }
                return {
                    "review_opened": True,
                    "delivery_id": delivery.delivery_id,
                    "ack_status": delivery.status.value,
                }
        return {"review_opened": True}

    if at == ActionType.ASK_CLARIFICATION.value:
        questions = list(payload.get("questions") or [])
        if payload.get("question") and not questions:
            questions = [{"field": payload.get("field") or "general", "text": payload["question"]}]
        asked = list(state.asked_question_fields_json or [])
        sent = []
        for q in questions[: get_settings().max_clarifying_questions]:
            field = q.get("field") or f"q{len(sent)+1}"
            if field in asked:
                continue
            rl = _reserve(outreach_limit, db, lead.id)
            if not rl.allowed:
                return _suppress(action, rl.reason)  # type: ignore[return-value]
            body, ver = render_template(
                "clarification_v1",
                language=q.get("language") or lang,
                question=q.get("text") or "",
                name=lead.customer_name,
            )
            delivery = messaging.send(
                db,
                lead_id=lead.id,
                body=body,
                channel=lead.primary_source,
                template_id="clarification_v1",
                idempotency_key=f"{action.idempotency_key}:{field}",
                metadata={"field": field, "template_version": ver},
            )
            if delivery.status.value == "failed":
                _release_reserved(db, lead.id, "outreach")
                raise RuntimeError(delivery.error or "delivery_failed")
            asked.append(field)
            sent.append({"field": field, "delivery_id": delivery.delivery_id, "text": body})
        if not sent and not questions:
            return {"status": "suppressed", "reason": "no_clarification_questions"}
        state.asked_question_fields_json = asked
        state.clarification_attempt = (state.clarification_attempt or 0) + 1
        lead.clarification_attempt = state.clarification_attempt
        hours = get_settings().clarification_expiry_hours
        expires = utcnow() + timedelta(hours=hours)
        state.clarification_expires_at = expires
        lead.clarification_expires_at = expires
        state.phase = ConversationPhase.AWAITING_CLARIFICATION.value
        try:
            transition_lead_status(
                db, lead, LeadStatus.AWAITING_CLARIFICATION, correlation_id=action.correlation_id
            )
        except InvalidStatusTransition:
            lead.status = LeadStatus.AWAITING_CLARIFICATION.value
        return {"questions_sent": sent, "expires_at": expires.isoformat()}

    if at == ActionType.SEND_FOLLOW_UP.value:
        rl = _reserve(warm_followup_limit, db, lead.id)
        if not rl.allowed:
            return {"status": "suppressed", "reason": rl.reason}
        rl2 = _reserve(outreach_limit, db, lead.id)
        if not rl2.allowed:
            _release_reserved(db, lead.id, "warm_followup")
            return {"status": "suppressed", "reason": rl2.reason}
        missing = payload.get("missing_prompt")
        body, ver = render_template(
            "warm_followup_v1",
            language=lang,
            name=lead.customer_name,
            company=lead.company,
            service=_service_label(lead),
            missing_prompt=missing,
        )
        delivery = messaging.send(
            db,
            lead_id=lead.id,
            body=body,
            channel=lead.primary_source,
            template_id="warm_followup_v1",
            idempotency_key=action.idempotency_key,
            metadata={"template_version": ver},
        )
        if delivery.status.value == "failed":
            _release_reserved(db, lead.id, "warm_followup", "outreach")
            raise RuntimeError(delivery.error or "delivery_failed")
        state.phase = ConversationPhase.FOLLOW_UP_SENT.value
        try:
            transition_lead_status(
                db, lead, LeadStatus.FOLLOW_UP_SENT, correlation_id=action.correlation_id
            )
        except InvalidStatusTransition:
            lead.status = LeadStatus.FOLLOW_UP_SENT.value
        return {"delivery_id": delivery.delivery_id, "body": body}

    if at == ActionType.NURTURE.value:
        rl = _reserve(outreach_limit, db, lead.id)
        if not rl.allowed:
            return {"status": "suppressed", "reason": rl.reason}
        body, ver = render_template(
            "nurture_v1",
            language=lang,
            name=lead.customer_name,
            service=_service_label(lead),
        )
        delivery = messaging.send(
            db,
            lead_id=lead.id,
            body=body,
            channel=lead.primary_source,
            template_id="nurture_v1",
            idempotency_key=action.idempotency_key,
            metadata={"template_version": ver},
        )
        if delivery.status.value == "failed":
            _release_reserved(db, lead.id, "outreach")
            raise RuntimeError(delivery.error or "delivery_failed")
        try:
            transition_lead_status(
                db, lead, LeadStatus.NURTURING, correlation_id=action.correlation_id
            )
        except InvalidStatusTransition:
            lead.status = LeadStatus.NURTURING.value
        return {"delivery_id": delivery.delivery_id}

    if at == ActionType.BOOK_MEETING.value:
        # Invitation only — never confirm without acceptance
        existing_booking = db.scalar(
            select(Booking).where(
                Booking.lead_id == lead.id,
                Booking.status.in_(
                    [
                        BookingStatus.INVITED.value,
                        BookingStatus.AWAITING_SLOT.value,
                        BookingStatus.RESERVED.value,
                        BookingStatus.CONFIRMED.value,
                    ]
                ),
            )
        )
        if existing_booking and existing_booking.status == BookingStatus.CONFIRMED.value:
            return _suppress(action, "already_booked")  # type: ignore[return-value]

        rl = _reserve(outreach_limit, db, lead.id)
        if not rl.allowed:
            return {"status": "suppressed", "reason": rl.reason}

        if existing_booking is None:
            booking = Booking(
                booking_reference=f"SIM-{uuid.uuid4().hex[:8].upper()}",
                lead_id=lead.id,
                status=BookingStatus.INVITED.value,
                timezone=get_settings().business_timezone,
                customer_accepted=False,
            )
            db.add(booking)
            db.flush()
        else:
            booking = existing_booking

        body, ver = render_template(
            "hot_consultation_invite_v1",
            language=lang,
            name=lead.customer_name,
            company=lead.company,
            service=_service_label(lead),
        )
        delivery = messaging.send(
            db,
            lead_id=lead.id,
            body=body,
            channel=lead.primary_source,
            template_id="hot_consultation_invite_v1",
            idempotency_key=action.idempotency_key,
            metadata={"template_version": ver, "booking_reference": booking.booking_reference},
        )
        if delivery.status.value == "failed":
            _release_reserved(db, lead.id, "outreach")
            raise RuntimeError(delivery.error or "delivery_failed")
        state.phase = ConversationPhase.AWAITING_BOOKING_ACCEPT.value
        state.active_booking_id = booking.id
        try:
            transition_lead_status(
                db, lead, LeadStatus.BOOKING_PENDING, correlation_id=action.correlation_id
            )
        except InvalidStatusTransition:
            lead.status = LeadStatus.BOOKING_PENDING.value
        return {
            "delivery_id": delivery.delivery_id,
            "booking_id": booking.id,
            "booking_reference": booking.booking_reference,
            "awaiting": "customer_acceptance",
        }

    if at == ActionType.SLOT_OFFER.value:
        rl = _reserve(transactional_limit, db, lead.id)
        if not rl.allowed:
            return {"status": "suppressed", "reason": rl.reason}
        cal = get_calendar_provider()
        slots = cal.list_available(db, limit=3)
        if not slots:
            _release_reserved(db, lead.id, "transactional")
            return {"status": "failed", "reason": "no_slots_available"}
        lines = []
        ids = []
        for s in slots:
            local = s.starts_at.astimezone(__import__("zoneinfo").ZoneInfo(s.timezone))
            lines.append(f"- {s.slot_public_id}: {local.strftime('%a %d %b %Y %H:%M')} {s.timezone}")
            ids.append(s.slot_public_id)
        body, ver = render_template(
            "slot_offer_v1",
            language=lang,
            name=lead.customer_name,
            slots_block="\n".join(lines),
        )
        delivery = messaging.send(
            db,
            lead_id=lead.id,
            body=body,
            channel=lead.primary_source,
            template_id="slot_offer_v1",
            idempotency_key=action.idempotency_key,
            metadata={"template_version": ver, "slot_ids": ids},
        )
        if delivery.status.value == "failed":
            _release_reserved(db, lead.id, "transactional")
            raise RuntimeError(delivery.error or "delivery_failed")
        state.pending_slot_ids_json = ids
        state.phase = ConversationPhase.AWAITING_SLOT_SELECTION.value
        booking = db.get(Booking, state.active_booking_id) if state.active_booking_id else None
        if booking:
            booking.status = BookingStatus.AWAITING_SLOT.value
        return {"delivery_id": delivery.delivery_id, "slot_ids": ids, "body": body}

    raise ValueError(f"Unsupported action type: {at}")


def process_pending_actions(db: Session, *, limit: int = 20) -> list[dict[str, Any]]:
    now = utcnow()
    rows = db.scalars(
        select(OutboundAction)
        .where(
            OutboundAction.status.in_([ActionStatus.PENDING.value, ActionStatus.FAILED.value]),
        )
        .order_by(OutboundAction.created_at.asc())
        .limit(limit)
    ).all()
    results = []
    for action in rows:
        if action.status == ActionStatus.FAILED.value:
            if action.attempt_count >= action.max_retries:
                continue
            if action.next_retry_at and action.next_retry_at > now:
                continue
            # Recheck opt-out before retry
            lead = db.get(Lead, action.lead_id)
            if lead and lead.opted_out:
                results.append(_suppress(action, "opted_out_before_retry"))
                continue
        results.append(execute_action(db, action))
    db.commit()
    return results


def route_decision_to_actions(
    db: Session,
    lead: Lead,
    decision: str,
    *,
    correlation_id: str,
    webhook_event_id: int | None = None,
    clarifying_questions: list[dict[str, Any]] | None = None,
    score_label: str | None = None,
) -> list[OutboundAction]:
    """Map routing decision to queued actions and execute immediately for demo responsiveness."""
    actions: list[OutboundAction] = []
    base_key = f"{lead.id}:{correlation_id}:{decision}"

    if decision in {RoutingDecision.SUPPRESS_OPTED_OUT.value, RoutingDecision.SUPPRESS_COMMUNICATION.value}:
        a = enqueue_action(
            db,
            lead_id=lead.id,
            action_type=ActionType.SUPPRESS_COMMUNICATION.value,
            idempotency_key=base_key,
            payload={"reason": decision},
            webhook_event_id=webhook_event_id,
            correlation_id=correlation_id,
        )
        execute_action(db, a)
        actions.append(a)
        return actions

    if decision == RoutingDecision.HUMAN_REVIEW.value:
        a = enqueue_action(
            db,
            lead_id=lead.id,
            action_type=ActionType.HUMAN_REVIEW.value,
            idempotency_key=base_key,
            payload={"reason": "Routing decision: human review"},
            webhook_event_id=webhook_event_id,
            correlation_id=correlation_id,
        )
        execute_action(db, a)
        actions.append(a)
        return actions

    if decision == RoutingDecision.ASK_CLARIFICATION.value:
        questions = list(clarifying_questions or [])
        if not questions:
            # A Hot score can be withheld with no missing-field list, for example when
            # budget is "unclear" rather than unknown. Still ask one question.
            questions = [
                {
                    "field": "purchase_readiness",
                    "language": "en",
                    "text": "Before we schedule a consultation, could you confirm whether a budget is approved, who will decide, and when you want to start?",
                }
            ]
        a = enqueue_action(
            db,
            lead_id=lead.id,
            action_type=ActionType.ASK_CLARIFICATION.value,
            idempotency_key=base_key,
            payload={"questions": questions},
            webhook_event_id=webhook_event_id,
            correlation_id=correlation_id,
        )
        execute_action(db, a)
        actions.append(a)
        return actions

    if decision == RoutingDecision.BOOK_MEETING.value:
        a = enqueue_action(
            db,
            lead_id=lead.id,
            action_type=ActionType.BOOK_MEETING.value,
            idempotency_key=base_key,
            payload={},
            webhook_event_id=webhook_event_id,
            correlation_id=correlation_id,
        )
        execute_action(db, a)
        actions.append(a)
        return actions

    if decision == RoutingDecision.SEND_FOLLOW_UP.value:
        missing_prompt = None
        qs = clarifying_questions or []
        if qs:
            missing_prompt = qs[0].get("text")
        a = enqueue_action(
            db,
            lead_id=lead.id,
            action_type=ActionType.SEND_FOLLOW_UP.value,
            idempotency_key=base_key,
            payload={"missing_prompt": missing_prompt},
            webhook_event_id=webhook_event_id,
            correlation_id=correlation_id,
        )
        execute_action(db, a)
        actions.append(a)
        return actions

    if decision in {RoutingDecision.NURTURE.value, RoutingDecision.PARK.value}:
        fit = (lead.extracted_fields_json or {}).get("service_fit")
        if decision == RoutingDecision.NURTURE.value and fit in {"partial", "strong"}:
            a = enqueue_action(
                db,
                lead_id=lead.id,
                action_type=ActionType.NURTURE.value,
                idempotency_key=base_key,
                payload={},
                webhook_event_id=webhook_event_id,
                correlation_id=correlation_id,
            )
        else:
            a = enqueue_action(
                db,
                lead_id=lead.id,
                action_type=ActionType.PARK.value,
                idempotency_key=base_key,
                payload={
                    "reason": "out_of_scope_or_noncommercial"
                    if fit == "out_of_scope"
                    else "insufficient_justification_for_outbound"
                },
                webhook_event_id=webhook_event_id,
                correlation_id=correlation_id,
            )
        execute_action(db, a)
        actions.append(a)
        return actions

    return actions
