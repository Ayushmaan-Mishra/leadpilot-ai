"""Phase 4 actions, bookings, replies, calendar, and demo endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domain.enums import ActionStatus, BookingStatus
from app.models.crm import Lead, Message
from app.models.phase4 import Booking, CalendarSlot, FeedbackRecord, OutboundAction
from app.services.actions import enqueue_action, execute_action, process_pending_actions
from app.services.booking import cancel_booking, reschedule_booking
from app.services.calendar import get_calendar_provider
from app.services.clarification_expiry import demo_expire_lead_clarification, process_expired_clarifications
from app.services.crm import add_activity, lead_to_dict, new_correlation_id, transition_lead_status, utcnow
from app.services.reply_handler import handle_customer_reply
from app.services.status_machine import InvalidStatusTransition
from app.domain.enums import LeadStatus, ReviewStatus
from app.models.crm import HumanReviewItem

router = APIRouter(tags=["phase4-actions"])


class ReplyRequest(BaseModel):
    external_event_id: str
    body: str
    source: str = "website"
    use_gemini: bool = False


class ExecuteActionRequest(BaseModel):
    action_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None


class RescheduleRequest(BaseModel):
    actor: str = "human"


class FeedbackRequest(BaseModel):
    feedback_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    outcome: str | None = None
    notes: str | None = None
    actor: str = "human"


class ReviewAcceptRequest(BaseModel):
    assigned_owner: str
    notes: str | None = None
    actor: str = "human"
    approve_follow_up: bool = False


class DemoExpireRequest(BaseModel):
    lead_id: int | None = None


@router.post("/api/leads/{lead_id}/reply")
def lead_reply(lead_id: int, body: ReplyRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    return handle_customer_reply(
        db,
        lead_id,
        external_event_id=body.external_event_id,
        body=body.body,
        source=body.source,
        use_gemini_for_nl=body.use_gemini,
    )


@router.post("/api/leads/{lead_id}/execute-action")
def execute_lead_action(
    lead_id: int, body: ExecuteActionRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    key = body.idempotency_key or f"manual:{lead_id}:{body.action_type}:{new_correlation_id()}"
    action = enqueue_action(
        db,
        lead_id=lead_id,
        action_type=body.action_type,
        idempotency_key=key,
        payload=body.payload,
        correlation_id=new_correlation_id(),
    )
    result = execute_action(db, action)
    db.commit()
    return result


@router.get("/api/leads/{lead_id}/conversation")
def lead_conversation(lead_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    msgs = db.scalars(
        select(Message).where(Message.lead_id == lead_id).order_by(Message.created_at.asc())
    ).all()
    return {
        "items": [
            {
                "id": m.id,
                "direction": m.direction,
                "body": m.body,
                "simulated": m.simulated,
                "metadata": m.metadata_json,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in msgs
        ]
    }


@router.get("/api/leads/{lead_id}/actions")
def lead_actions(lead_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    rows = db.scalars(
        select(OutboundAction)
        .where(OutboundAction.lead_id == lead_id)
        .order_by(OutboundAction.created_at.desc())
    ).all()
    return {"items": [_action_dict(a) for a in rows]}


@router.get("/api/actions")
def list_actions(
    db: Session = Depends(get_db),
    status: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    stmt = select(OutboundAction)
    if status:
        stmt = stmt.where(OutboundAction.status == status)
    rows = db.scalars(stmt.order_by(OutboundAction.created_at.desc()).offset(offset).limit(limit)).all()
    return {"items": [_action_dict(a) for a in rows]}


@router.post("/api/actions/{action_id}/retry")
def retry_action(action_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    action = db.get(OutboundAction, action_id)
    if not action:
        raise HTTPException(404, "Action not found")
    lead = db.get(Lead, action.lead_id)
    if lead and lead.opted_out:
        action.status = ActionStatus.SUPPRESSED.value
        action.suppression_reason = "opted_out_before_retry"
        db.commit()
        raise HTTPException(400, "Lead opted out — retry suppressed")
    action.status = ActionStatus.PENDING.value
    result = execute_action(db, action)
    db.commit()
    return result


@router.post("/api/actions/process-pending")
def process_pending(db: Session = Depends(get_db), limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    return {"processed": process_pending_actions(db, limit=limit)}


@router.get("/api/calendar/availability")
def calendar_availability(db: Session = Depends(get_db), limit: int = Query(5, ge=1, le=20)) -> dict[str, Any]:
    cal = get_calendar_provider()
    slots = cal.list_available(db, limit=limit)
    db.commit()
    return {
        "timezone": cal.tz_name,
        "duration_minutes": cal.duration,
        "items": [
            {
                "slot_public_id": s.slot_public_id,
                "starts_at": s.starts_at.isoformat(),
                "ends_at": s.ends_at.isoformat(),
                "status": s.status,
            }
            for s in slots
        ],
        "note": "Simulated calendar — future weekday slots only.",
    }


@router.get("/api/bookings")
def list_bookings(
    db: Session = Depends(get_db),
    lead_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    stmt = select(Booking)
    if lead_id is not None:
        stmt = stmt.where(Booking.lead_id == lead_id)
    if status:
        stmt = stmt.where(Booking.status == status)
    rows = db.scalars(stmt.order_by(Booking.created_at.desc())).all()
    return {"items": [_booking_dict(b) for b in rows]}


@router.get("/api/bookings/{booking_id}")
def get_booking(booking_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    b = db.get(Booking, booking_id)
    if not b:
        raise HTTPException(404, "Booking not found")
    return _booking_dict(b)


@router.post("/api/bookings/{booking_id}/cancel")
def api_cancel_booking(booking_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    b = db.get(Booking, booking_id)
    if not b:
        raise HTTPException(404, "Booking not found")
    lead = db.get(Lead, b.lead_id)
    assert lead
    result = cancel_booking(db, b, correlation_id=new_correlation_id(), lead=lead)
    db.commit()
    return result


@router.post("/api/bookings/{booking_id}/reschedule")
def api_reschedule_booking(
    booking_id: int, body: RescheduleRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    b = db.get(Booking, booking_id)
    if not b:
        raise HTTPException(404, "Booking not found")
    lead = db.get(Lead, b.lead_id)
    assert lead
    result = reschedule_booking(db, b, correlation_id=new_correlation_id(), lead=lead)
    db.commit()
    return result


@router.post("/api/reviews/{review_id}/accept")
def accept_review(review_id: int, body: ReviewAcceptRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    item = db.get(HumanReviewItem, review_id)
    if not item:
        raise HTTPException(404, "Review not found")
    item.status = ReviewStatus.IN_PROGRESS.value
    item.assigned_owner = body.assigned_owner
    history = list(item.resolution_history_json or [])
    history.append(
        {
            "at": utcnow().isoformat(),
            "actor": body.actor,
            "event": "accepted",
            "notes": body.notes,
            "owner": body.assigned_owner,
        }
    )
    item.resolution_history_json = history
    lead = db.get(Lead, item.lead_id)
    if lead:
        lead.owner = body.assigned_owner
        try:
            transition_lead_status(
                db, lead, LeadStatus.HANDED_OVER, actor=body.actor, correlation_id=new_correlation_id(), reason="review_accepted"
            )
        except InvalidStatusTransition:
            lead.status = LeadStatus.HANDED_OVER.value
        add_activity(
            db,
            lead.id,
            activity_type="handover_accepted",
            summary=f"Handover accepted by {body.assigned_owner}",
            actor=body.actor,
        )
        db.add(
            FeedbackRecord(
                lead_id=lead.id,
                review_id=item.id,
                actor=body.actor,
                feedback_type="handover_accepted",
                payload_json={"approve_follow_up": body.approve_follow_up, "notes": body.notes},
                outcome="accepted",
                notes=body.notes,
            )
        )
    db.commit()
    return {"review_id": item.id, "status": item.status, "owner": item.assigned_owner, "lead": lead_to_dict(lead) if lead else None}


@router.post("/api/leads/{lead_id}/feedback")
def lead_feedback(lead_id: int, body: FeedbackRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    row = FeedbackRecord(
        lead_id=lead_id,
        actor=body.actor,
        feedback_type=body.feedback_type,
        payload_json=body.payload,
        outcome=body.outcome,
        notes=body.notes,
    )
    db.add(row)
    add_activity(
        db,
        lead_id,
        activity_type="human_feedback",
        summary=f"Feedback: {body.feedback_type}",
        actor=body.actor,
        details=body.payload,
    )
    db.commit()
    return {"id": row.id, "feedback_type": row.feedback_type, "note": "Stored for future evaluation — does not auto-retrain scoring."}


@router.post("/api/demo/process-expired-clarifications")
def demo_expire(body: DemoExpireRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if body.lead_id is not None:
        return demo_expire_lead_clarification(db, body.lead_id)
    return {"processed": process_expired_clarifications(db)}


def _action_dict(a: OutboundAction) -> dict[str, Any]:
    return {
        "id": a.id,
        "lead_id": a.lead_id,
        "action_type": a.action_type,
        "idempotency_key": a.idempotency_key,
        "status": a.status,
        "attempt_count": a.attempt_count,
        "delivery_reference": a.delivery_reference,
        "failure_reason": a.failure_reason,
        "suppression_reason": a.suppression_reason,
        "result": a.result_json,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def _booking_dict(b: Booking) -> dict[str, Any]:
    return {
        "id": b.id,
        "booking_reference": b.booking_reference,
        "lead_id": b.lead_id,
        "slot_id": b.slot_id,
        "status": b.status,
        "timezone": b.timezone,
        "starts_at": b.starts_at.isoformat() if b.starts_at else None,
        "ends_at": b.ends_at.isoformat() if b.ends_at else None,
        "customer_accepted": b.customer_accepted,
        "simulated_meeting_label": b.simulated_meeting_label,
        "join_link": None,
        "note": "Simulated booking — no real calendar invite or Meet/Teams URL.",
    }
