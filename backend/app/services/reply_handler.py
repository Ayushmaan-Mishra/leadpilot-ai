"""Customer reply handling — deterministic for known actions; Gemini only when needed."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.enums import (
    BookingStatus,
    ConversationPhase,
    LeadStatus,
    ReviewPriority,
    RoutingDecision,
)
from app.models.crm import Conversation, Lead, Message
from app.models.phase4 import Booking, CustomerReplyEvent, LeadConversationState
from app.schemas.lead import LeadSource, NormalisedLead
from app.schemas.qualification import QualificationExtraction
from app.services.actions import _get_or_create_state
from app.services.audit import write_audit
from app.services.booking import confirm_slot, offer_slots
from app.services.clarification import merge_extraction
from app.services.crm import (
    add_activity,
    apply_qualification_to_lead,
    apply_score_to_lead,
    create_review,
    mark_opted_out,
    new_correlation_id,
    transition_lead_status,
    utcnow,
)
from app.services.guardrails import evaluate_guardrails
from app.services.qualification_agent import QualificationAgent
from app.services.scoring import compute_automation_confidence, score_lead
from app.services.status_machine import InvalidStatusTransition


YES_RE = re.compile(r"^\s*(yes|y|haan|haaji|sure|ok|okay|book|interested)\b", re.I)
NO_RE = re.compile(r"^\s*(no|n|nahi|nope|decline|not interested)\b", re.I)
CANCEL_RE = re.compile(r"\b(cancel|cancel booking|cancel meeting)\b", re.I)
RESCHEDULE_RE = re.compile(r"\b(reschedule|change slot|another time)\b", re.I)
SLOT_RE = re.compile(
    r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
    re.I,
)
HUMAN_RE = re.compile(r"speak\s+to\s+(a\s+)?(human|person|manager)|talk\s+to\s+(a\s+)?human", re.I)
OPT_OUT_RE = re.compile(r"\b(opt[\s-]?out|unsubscribe|stop messaging|do not contact)\b", re.I)


def handle_customer_reply(
    db: Session,
    lead_id: int,
    *,
    external_event_id: str,
    body: str,
    source: str = "website",
    use_gemini_for_nl: bool = True,
) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if lead is None:
        return {"ok": False, "error": "lead_not_found"}

    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    existing = db.scalar(
        select(CustomerReplyEvent).where(
            CustomerReplyEvent.lead_id == lead_id,
            CustomerReplyEvent.external_event_id == external_event_id,
        )
    )
    if existing is not None:
        return {
            "ok": True,
            "idempotent_replay": True,
            "result": existing.result_json,
        }

    event = CustomerReplyEvent(
        lead_id=lead_id,
        external_event_id=external_event_id,
        source=source,
        body=body,
        payload_hash=digest,
    )
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(CustomerReplyEvent).where(
                CustomerReplyEvent.lead_id == lead_id,
                CustomerReplyEvent.external_event_id == external_event_id,
            )
        )
        return {"ok": True, "idempotent_replay": True, "result": existing.result_json if existing else None}

    correlation_id = new_correlation_id()
    # Persist inbound message
    convo = db.scalar(select(Conversation).where(Conversation.lead_id == lead_id).limit(1))
    if convo is None:
        convo = Conversation(lead_id=lead_id, channel=source)
        db.add(convo)
        db.flush()
    db.add(
        Message(
            conversation_id=convo.id,
            lead_id=lead_id,
            direction="inbound",
            body=body,
            simulated=True,
            metadata_json={"external_event_id": external_event_id, "source": source},
        )
    )
    lead.last_interaction_at = utcnow()

    # Guardrails on reply
    pseudo = NormalisedLead(
        external_event_id=external_event_id,
        source=LeadSource.WEBSITE if source != "instagram" else LeadSource.INSTAGRAM,
        source_identity=str(lead_id),
        original_message=body,
        received_at=utcnow(),
        email=lead.email,
        phone=lead.phone,
        customer_name=lead.customer_name,
        instagram_username=lead.instagram_username,
    )
    flags = evaluate_guardrails(pseudo)
    if flags.opt_out_detected or OPT_OUT_RE.search(body):
        mark_opted_out(db, lead, correlation_id=correlation_id, reason="reply_opt_out")
        result = {"ok": True, "handled_as": "opt_out", "suppressed_future": True}
        event.result_json = result
        db.commit()
        return result
    if flags.sensitive_case or HUMAN_RE.search(body) or flags.prompt_injection_suspected:
        create_review(
            db,
            lead.id,
            reason="; ".join(flags.reasons) or "Sensitive/human request in reply",
            priority=ReviewPriority.CRITICAL if flags.sensitive_case else ReviewPriority.HIGH,
            correlation_id=correlation_id,
        )
        try:
            transition_lead_status(db, lead, LeadStatus.HUMAN_REVIEW, correlation_id=correlation_id)
        except InvalidStatusTransition:
            lead.status = LeadStatus.HUMAN_REVIEW.value
        result = {
            "ok": True,
            "handled_as": "human_review",
            "injection": flags.prompt_injection_suspected,
            "no_unauthorised_action": True,
        }
        event.result_json = result
        db.commit()
        return result

    state = _get_or_create_state(db, lead_id)
    text = body.strip()

    # Booking cancel / reschedule
    if CANCEL_RE.search(text):
        booking = db.get(Booking, state.active_booking_id) if state.active_booking_id else None
        if booking is None:
            booking = db.scalar(select(Booking).where(Booking.lead_id == lead_id).order_by(Booking.id.desc()))
        if booking:
            from app.services.booking import cancel_booking

            result = {"ok": True, "handled_as": "cancel", **cancel_booking(db, booking, correlation_id=correlation_id, lead=lead)}
            event.result_json = result
            db.commit()
            return result

    if RESCHEDULE_RE.search(text):
        booking = db.get(Booking, state.active_booking_id) if state.active_booking_id else None
        if booking:
            from app.services.booking import reschedule_booking

            result = {
                "ok": True,
                "handled_as": "reschedule",
                **reschedule_booking(db, booking, correlation_id=correlation_id, lead=lead),
            }
            event.result_json = result
            db.commit()
            return result

    # Explicit slot ID selection
    slot_match = SLOT_RE.search(text)
    if slot_match and state.phase in {
        ConversationPhase.AWAITING_SLOT_SELECTION.value,
        ConversationPhase.AWAITING_BOOKING_ACCEPT.value,
    }:
        if not state.active_booking_id:
            return {"ok": False, "error": "no_booking"}
        booking = db.get(Booking, state.active_booking_id)
        if booking and not booking.customer_accepted:
            result = {"ok": False, "error": "booking_without_acceptance_rejected"}
            event.result_json = result
            db.commit()
            return result
        result = {
            "ok": True,
            "handled_as": "slot_selection",
            **confirm_slot(db, lead, slot_match.group(1), correlation_id=correlation_id),
        }
        event.result_json = result
        db.commit()
        return result

    # Accept consultation invite
    if state.phase == ConversationPhase.AWAITING_BOOKING_ACCEPT.value and YES_RE.search(text):
        booking = db.get(Booking, state.active_booking_id) if state.active_booking_id else None
        if booking:
            booking.customer_accepted = True
            booking.status = BookingStatus.AWAITING_SLOT.value
        offered = offer_slots(db, lead, correlation_id=correlation_id)
        result = {"ok": True, "handled_as": "booking_accepted", "slot_offer": offered}
        event.result_json = result
        db.commit()
        return result

    if state.phase == ConversationPhase.AWAITING_BOOKING_ACCEPT.value and NO_RE.search(text):
        result = {"ok": True, "handled_as": "booking_declined"}
        state.phase = ConversationPhase.IDLE.value
        event.result_json = result
        db.commit()
        return result

    # Ambiguous slot selection
    if state.phase == ConversationPhase.AWAITING_SLOT_SELECTION.value and not slot_match:
        result = {
            "ok": True,
            "handled_as": "ambiguous_slot_selection",
            "message": "Please reply with one of the offered SLOT IDs.",
            "pending_slot_ids": state.pending_slot_ids_json,
        }
        event.result_json = result
        db.commit()
        return result

    # Clarification / warm follow-up / new business info → requalify
    previous = None
    if lead.extracted_fields_json:
        try:
            previous = QualificationExtraction.model_validate(lead.extracted_fields_json)
        except Exception:  # noqa: BLE001 — partial CRM fields are common after manual seed/edits
            patched = {
                "extraction_confidence": float(lead.confidence or 0.5),
                "evidence": [],
                **dict(lead.extracted_fields_json),
            }
            try:
                previous = QualificationExtraction.model_validate(patched)
            except Exception:  # noqa: BLE001
                previous = None

    extraction = None
    api_calls = 0
    if use_gemini_for_nl:
        agent = QualificationAgent()
        normalised = NormalisedLead(
            external_event_id=external_event_id,
            source=LeadSource.WEBSITE if source != "instagram" else LeadSource.INSTAGRAM,
            source_identity=str(lead_id),
            customer_name=lead.customer_name,
            email=lead.email,
            phone=lead.phone,
            company=lead.company,
            location=lead.location,
            instagram_username=lead.instagram_username,
            original_message=lead.original_enquiry or "",
            conversation_context=[body],
            received_at=utcnow(),
        )
        try:
            gen = agent.extract(normalised, subsequent_reply=body)
            extraction = gen.parsed  # type: ignore[assignment]
            api_calls = gen.api_call_count
            if previous:
                extraction = merge_extraction(previous, extraction)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": f"requalify_failed:{exc}", "handled_as": "error"}
            event.result_json = result
            db.commit()
            return result
    else:
        # Deterministic merge of free-text without Gemini (tests)
        extraction = previous or QualificationExtraction(
            extraction_confidence=0.5,
            budget_availability="unknown",  # type: ignore[arg-type]
            urgency="unknown",  # type: ignore[arg-type]
            decision_authority="unknown",  # type: ignore[arg-type]
            service_fit="unknown",  # type: ignore[arg-type]
            purchase_intent="unknown",  # type: ignore[arg-type]
        )

    assert extraction is not None
    apply_qualification_to_lead(
        db,
        lead,
        extraction,
        webhook_event_id=None,
        correlation_id=correlation_id,
        prompt_version="reply_requalify",
        model_name="gemini" if use_gemini_for_nl else "deterministic",
        outcome="requalified",
        automation_confidence=None,
        model_confidence=extraction.extraction_confidence,
        latency_ms=None,
        token_usage=None,
        api_call_count=api_calls,
        success=True,
        failure_reason=None,
    )
    auto_conf, _ = compute_automation_confidence(
        model_confidence=extraction.extraction_confidence,
        extraction=extraction,
        schema_valid=True,
    )
    score = score_lead(
        extraction,
        automation_confidence=auto_conf,
        opted_out=lead.opted_out,
    )
    apply_score_to_lead(db, lead, score, correlation_id=correlation_id)
    state.phase = ConversationPhase.IDLE.value
    state.clarification_expires_at = None
    lead.clarification_expires_at = None

    follow_on = None
    if score.score_label.value == "Hot" and score.routing_decision == RoutingDecision.BOOK_MEETING:
        from app.services.actions import route_decision_to_actions

        follow_on = [
            a.id
            for a in route_decision_to_actions(
                db,
                lead,
                RoutingDecision.BOOK_MEETING.value,
                correlation_id=correlation_id,
                score_label="Hot",
            )
        ]
        # If already in booking, invite may suppress as duplicate — OK

    result = {
        "ok": True,
        "handled_as": "requalified",
        "score": {
            "numerical_score": score.numerical_score,
            "score_label": score.score_label.value,
            "routing_decision": score.routing_decision.value,
        },
        "api_call_count": api_calls,
        "follow_on_actions": follow_on,
    }
    event.result_json = result
    add_activity(
        db,
        lead.id,
        activity_type="customer_reply_processed",
        summary=f"Reply handled as {result['handled_as']}",
        correlation_id=correlation_id,
    )
    write_audit(
        db,
        correlation_id=correlation_id,
        event_type="customer_reply",
        summary="Customer reply processed",
        lead_id=lead.id,
        payload={"handled_as": result["handled_as"], "external_event_id": external_event_id},
    )
    db.commit()
    return result
