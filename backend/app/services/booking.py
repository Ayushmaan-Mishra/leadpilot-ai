"""Consultation booking — simulated calendar, no fabricated Meet URLs."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enums import ActionType, BookingStatus, ConversationPhase, LeadStatus, SlotStatus
from app.models.crm import Lead
from app.models.phase4 import Booking, CalendarSlot, LeadConversationState
from app.services.actions import _get_or_create_state, enqueue_action, execute_action
from app.services.calendar import get_calendar_provider
from app.services.crm import add_activity, transition_lead_status, utcnow
from app.services.messaging import get_messaging_provider
from app.services.rate_limits import transactional_limit
from app.services.status_machine import InvalidStatusTransition
from app.services.templates import render_template


MEETING_LABEL = "SIMULATED Google Meet / Teams consultation (no real join link)"


def offer_slots(db: Session, lead: Lead, *, correlation_id: str) -> dict[str, Any]:
    action = enqueue_action(
        db,
        lead_id=lead.id,
        action_type=ActionType.SLOT_OFFER.value,
        idempotency_key=f"{lead.id}:{correlation_id}:slot_offer",
        correlation_id=correlation_id,
    )
    return execute_action(db, action)


def confirm_slot(
    db: Session,
    lead: Lead,
    slot_public_id: str,
    *,
    correlation_id: str,
) -> dict[str, Any]:
    state = _get_or_create_state(db, lead.id)
    booking = db.get(Booking, state.active_booking_id) if state.active_booking_id else None
    if booking is None:
        booking = db.scalar(
            select(Booking).where(
                Booking.lead_id == lead.id,
                Booking.status.in_(
                    [BookingStatus.INVITED.value, BookingStatus.AWAITING_SLOT.value, BookingStatus.RESERVED.value]
                ),
            )
        )
    if booking is None:
        return {"ok": False, "error": "no_active_booking"}
    if not booking.customer_accepted:
        return {"ok": False, "error": "booking_without_acceptance_rejected"}

    confirm_key = f"confirm:{lead.id}:{slot_public_id}"
    if booking.confirmation_idempotency_key == confirm_key and booking.status == BookingStatus.CONFIRMED.value:
        return {"ok": True, "replay": True, "booking_reference": booking.booking_reference}

    cal = get_calendar_provider()
    slot = cal.get_slot(db, slot_public_id)
    if slot is None:
        return {"ok": False, "error": "unknown_slot"}
    starts = slot.starts_at
    if starts.tzinfo is None:
        from datetime import timezone as _tz

        starts = starts.replace(tzinfo=_tz.utc)
    if starts <= utcnow():
        slot.status = SlotStatus.EXPIRED.value
        return {"ok": False, "error": "slot_expired"}
    if slot.status == SlotStatus.BOOKED.value:
        return {"ok": False, "error": "slot_already_booked"}
    if slot.status == SlotStatus.HELD.value and slot.held_by_lead_id not in (None, lead.id):
        return {"ok": False, "error": "slot_held_by_other"}
    if state.pending_slot_ids_json and slot_public_id not in state.pending_slot_ids_json:
        return {"ok": False, "error": "slot_not_in_offered_list"}

    # Reserve / conflict detection under row update
    slot.status = SlotStatus.HELD.value
    slot.held_by_lead_id = lead.id
    slot.hold_expires_at = utcnow() + timedelta(minutes=get_settings().slot_hold_minutes)
    db.flush()

    # Double-booking prevention: another confirmed booking on same slot
    conflict = db.scalar(
        select(Booking).where(
            Booking.slot_id == slot.id,
            Booking.status == BookingStatus.CONFIRMED.value,
            Booking.id != booking.id,
        )
    )
    if conflict:
        slot.status = SlotStatus.BOOKED.value
        return {"ok": False, "error": "concurrent_slot_conflict"}

    rl = transactional_limit(db, lead.id)
    if not rl.allowed:
        return {"ok": False, "error": rl.reason}

    slot.status = SlotStatus.BOOKED.value
    booking.slot_id = slot.id
    booking.starts_at = slot.starts_at
    booking.ends_at = slot.ends_at
    booking.status = BookingStatus.CONFIRMED.value
    booking.simulated_meeting_label = MEETING_LABEL
    booking.confirmation_idempotency_key = confirm_key
    booking.updated_at = utcnow()
    state.phase = ConversationPhase.BOOKED.value
    state.active_booking_id = booking.id

    local = slot.starts_at.astimezone(ZoneInfo(slot.timezone))
    when_local = local.strftime("%a %d %b %Y %H:%M %Z")
    body, ver = render_template(
        "booking_confirm_v1",
        name=lead.customer_name,
        booking_ref=booking.booking_reference,
        when_local=when_local,
        meeting_label=MEETING_LABEL,
    )
    delivery = get_messaging_provider().send(
        db,
        lead_id=lead.id,
        body=body,
        channel=lead.primary_source,
        template_id="booking_confirm_v1",
        idempotency_key=confirm_key,
        metadata={"template_version": ver, "simulated": True},
    )
    try:
        transition_lead_status(db, lead, LeadStatus.MEETING_BOOKED, correlation_id=correlation_id)
    except InvalidStatusTransition:
        lead.status = LeadStatus.MEETING_BOOKED.value
    add_activity(
        db,
        lead.id,
        activity_type="booking_confirmed_simulated",
        summary=f"Simulated booking {booking.booking_reference}",
        details={"slot_id": slot.slot_public_id, "delivery_id": delivery.delivery_id},
        correlation_id=correlation_id,
    )
    return {
        "ok": True,
        "booking_id": booking.id,
        "booking_reference": booking.booking_reference,
        "when_local": when_local,
        "meeting_label": MEETING_LABEL,
        "delivery_id": delivery.delivery_id,
        "join_link": None,
        "note": "No real Google Meet/Teams link is generated in this demo.",
    }


def cancel_booking(db: Session, booking: Booking, *, correlation_id: str, lead: Lead) -> dict[str, Any]:
    if booking.status == BookingStatus.CANCELLED.value:
        return {"ok": True, "replay": True}
    if booking.slot_id:
        slot = db.get(CalendarSlot, booking.slot_id)
        if slot and slot.status == SlotStatus.BOOKED.value:
            slot.status = SlotStatus.AVAILABLE.value
            slot.held_by_lead_id = None
            slot.hold_expires_at = None
    booking.status = BookingStatus.CANCELLED.value
    booking.cancelled_at = utcnow()
    state = _get_or_create_state(db, lead.id)
    state.phase = ConversationPhase.IDLE.value
    state.active_booking_id = None
    body, _ = render_template(
        "booking_cancel_v1",
        name=lead.customer_name,
        booking_ref=booking.booking_reference,
    )
    rl = transactional_limit(db, lead.id)
    delivery_id = None
    if rl.allowed and not lead.opted_out:
        delivery = get_messaging_provider().send(
            db,
            lead_id=lead.id,
            body=body,
            channel=lead.primary_source,
            template_id="booking_cancel_v1",
            idempotency_key=f"cancel:{booking.booking_reference}",
        )
        delivery_id = delivery.delivery_id
    add_activity(
        db,
        lead.id,
        activity_type="booking_cancelled",
        summary=f"Cancelled {booking.booking_reference}",
        correlation_id=correlation_id,
    )
    return {"ok": True, "booking_reference": booking.booking_reference, "delivery_id": delivery_id}


def reschedule_booking(db: Session, booking: Booking, *, correlation_id: str, lead: Lead) -> dict[str, Any]:
    # Free old slot and re-enter slot selection
    if booking.slot_id:
        slot = db.get(CalendarSlot, booking.slot_id)
        if slot:
            slot.status = SlotStatus.AVAILABLE.value
            slot.held_by_lead_id = None
            slot.hold_expires_at = None
    booking.status = BookingStatus.AWAITING_SLOT.value
    booking.slot_id = None
    booking.starts_at = None
    booking.ends_at = None
    booking.customer_accepted = True
    booking.confirmation_idempotency_key = None
    state = _get_or_create_state(db, lead.id)
    state.active_booking_id = booking.id
    body, _ = render_template(
        "booking_reschedule_v1",
        name=lead.customer_name,
        booking_ref=booking.booking_reference,
    )
    get_messaging_provider().send(
        db,
        lead_id=lead.id,
        body=body,
        channel=lead.primary_source,
        template_id="booking_reschedule_v1",
        idempotency_key=f"reschedule-msg:{booking.booking_reference}:{correlation_id}",
    )
    return offer_slots(db, lead, correlation_id=correlation_id)
