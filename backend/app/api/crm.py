"""CRM API endpoints — local synthetic-data demo (not for public unauthenticated exposure)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.domain.enums import ErrorResolution, LeadStatus, ReviewStatus
from app.models.crm import (
    AuditLog,
    ErrorQueueItem,
    HumanReviewItem,
    Lead,
    LeadActivity,
    Message,
    ScoreHistory,
)
from app.schemas.qualification import QualificationExtraction
from app.services.crm import (
    apply_score_to_lead,
    crm_stats,
    lead_to_dict,
    list_conversation_leads,
    mark_opted_out,
    new_correlation_id,
    transition_lead_status,
)
from app.services.scoring import compute_automation_confidence, score_lead
from app.services.status_machine import InvalidStatusTransition

router = APIRouter(tags=["crm"])


class StatusUpdate(BaseModel):
    status: LeadStatus
    reason: str | None = None
    actor: str = "human"


class OwnerUpdate(BaseModel):
    owner: str
    actor: str = "human"


class OptOutRequest(BaseModel):
    reason: str = "user_opt_out"
    actor: str = "human"


class RescoreRequest(BaseModel):
    actor: str = "human"
    explanation: str | None = None


class ReviewResolveRequest(BaseModel):
    resolution_notes: str
    status: ReviewStatus = ReviewStatus.RESOLVED
    assigned_owner: str | None = None
    corrected_score_label: str | None = None
    corrected_numerical_score: float | None = None
    actor: str = "human"


class ErrorRetryRequest(BaseModel):
    actor: str = "human"
    force: bool = False


@router.get("/api/leads")
def list_leads(
    db: Session = Depends(get_db),
    status: str | None = None,
    score_label: str | None = None,
    source: str | None = None,
    opted_out: bool | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    sort: str = Query("created_at"),
    order: str = Query("desc"),
) -> dict[str, Any]:
    stmt = select(Lead)
    if status:
        stmt = stmt.where(Lead.status == status)
    if score_label:
        stmt = stmt.where(Lead.score_label == score_label)
    if opted_out is not None:
        stmt = stmt.where(Lead.opted_out.is_(opted_out))
    if source:
        # JSON containment approx: filter in Python for SQLite simplicity
        pass
    sort_col = getattr(Lead, sort, Lead.created_at)
    stmt = stmt.order_by(sort_col.desc() if order.lower() == "desc" else sort_col.asc())
    rows = db.scalars(stmt.offset(offset).limit(limit)).all()
    if source:
        rows = [r for r in rows if source in (r.sources_json or []) or r.primary_source == source]
    if q:
        ql = q.lower()
        rows = [
            r
            for r in rows
            if (r.customer_name and ql in r.customer_name.lower())
            or (r.email and ql in r.email.lower())
            or (r.company and ql in r.company.lower())
        ]
    return {"items": [lead_to_dict(r) for r in rows], "limit": limit, "offset": offset}


@router.get("/api/leads/{lead_id}")
def get_lead(lead_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead_to_dict(lead)


@router.get("/api/leads/{lead_id}/activities")
def get_activities(lead_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    rows = db.scalars(
        select(LeadActivity)
        .where(LeadActivity.lead_id == lead_id)
        .order_by(LeadActivity.created_at.asc())
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "activity_type": r.activity_type,
                "summary": r.summary,
                "details": r.details_json,
                "actor": r.actor,
                "correlation_id": r.correlation_id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.get("/api/leads/{lead_id}/scores")
def get_scores(lead_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    rows = db.scalars(
        select(ScoreHistory)
        .where(ScoreHistory.lead_id == lead_id)
        .order_by(ScoreHistory.created_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "numerical_score": r.numerical_score,
                "score_label": r.score_label,
                "reason": r.reason,
                "signals": r.signals_json,
                "confidence": r.confidence,
                "rubric_version": r.rubric_version,
                "routing_decision": r.routing_decision,
                "overrides": r.overrides_json,
                "actor": r.actor,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.get("/api/leads/{lead_id}/messages")
def get_messages(lead_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not db.get(Lead, lead_id):
        raise HTTPException(404, "Lead not found")
    rows = db.scalars(
        select(Message).where(Message.lead_id == lead_id).order_by(Message.created_at.asc())
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "conversation_id": r.conversation_id,
                "direction": r.direction,
                "body": r.body,
                "simulated": r.simulated,
                "metadata": r.metadata_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.patch("/api/leads/{lead_id}/status")
def patch_status(lead_id: int, body: StatusUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    try:
        transition_lead_status(
            db,
            lead,
            body.status,
            actor=body.actor,
            correlation_id=new_correlation_id(),
            reason=body.reason,
        )
        db.commit()
    except InvalidStatusTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return lead_to_dict(lead)


@router.patch("/api/leads/{lead_id}/owner")
def patch_owner(lead_id: int, body: OwnerUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    previous = lead.owner
    lead.owner = body.owner
    from app.services.crm import add_activity
    from app.services.audit import write_audit

    cid = new_correlation_id()
    add_activity(
        db,
        lead.id,
        activity_type="owner_reassigned",
        summary=f"Owner {previous} → {body.owner}",
        actor=body.actor,
        correlation_id=cid,
    )
    write_audit(
        db,
        correlation_id=cid,
        event_type="owner_reassigned",
        summary=f"Lead {lead.id} owner changed",
        lead_id=lead.id,
        payload={"from": previous, "to": body.owner, "actor": body.actor},
    )
    db.commit()
    return lead_to_dict(lead)


@router.post("/api/leads/{lead_id}/rescore")
def rescore_lead(lead_id: int, body: RescoreRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    extraction = None
    if lead.extracted_fields_json:
        extraction = QualificationExtraction.model_validate(lead.extracted_fields_json)
    auto_conf, _ = compute_automation_confidence(
        model_confidence=lead.confidence,
        extraction=extraction,
        schema_valid=extraction is not None,
    )
    score = score_lead(
        extraction,
        automation_confidence=auto_conf,
        opted_out=lead.opted_out,
    )
    cid = new_correlation_id()
    apply_score_to_lead(db, lead, score, correlation_id=cid, actor=body.actor)
    if body.explanation:
        from app.services.crm import add_activity

        add_activity(
            db,
            lead.id,
            activity_type="manual_rescore",
            summary=body.explanation,
            actor=body.actor,
            correlation_id=cid,
        )
    db.commit()
    return {"lead": lead_to_dict(lead), "score": {
        "numerical_score": score.numerical_score,
        "score_label": score.score_label.value,
        "routing_decision": score.routing_decision.value,
        "reason": score.reason,
    }}


@router.post("/api/leads/{lead_id}/opt-out")
def opt_out_lead(lead_id: int, body: OptOutRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    mark_opted_out(db, lead, correlation_id=new_correlation_id(), reason=body.reason)
    db.commit()
    return lead_to_dict(lead)


@router.get("/api/crm/stats")
def stats(db: Session = Depends(get_db)) -> dict[str, Any]:
    return crm_stats(db)


@router.get("/api/settings/public")
def settings_public() -> dict[str, Any]:
    s = get_settings()
    return {
        "llm_provider": s.llm_provider,
        "gemini_model": s.gemini_model,
        "demo_mode": s.demo_mode,
        "qualification_prompt_version": s.qualification_prompt_version,
        "scoring_version": s.scoring_rubric_version,
        "hot_threshold": s.hot_score_min,
        "warm_threshold": s.warm_score_min,
        "automation_confidence_threshold": s.automation_confidence_threshold,
        "max_outreach_per_24h": s.max_outreach_per_24h,
        "max_warm_followups_per_24h": s.max_warm_followups_per_24h,
        "max_transactional_replies_per_24h": s.max_transactional_replies_per_24h,
        "max_clarifying_questions": s.max_clarifying_questions,
        "clarification_expiry_hours": s.clarification_expiry_hours,
        "consultation_duration_minutes": s.consultation_duration_minutes,
        "business_timezone": s.business_timezone,
        "simulated_messaging": True,
        "simulated_calendar": True,
        "phase": 5,
        "app_version": s.app_version,
    }


@router.get("/api/conversations")
def list_conversations(
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return list_conversation_leads(db, limit=limit, offset=offset)


@router.get("/api/reviews")
def list_reviews(
    db: Session = Depends(get_db),
    status: str | None = "open",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    stmt = select(HumanReviewItem)
    if status:
        stmt = stmt.where(HumanReviewItem.status == status)
    rows = db.scalars(stmt.order_by(HumanReviewItem.created_at.desc()).offset(offset).limit(limit)).all()
    return {
        "items": [
            {
                "id": r.id,
                "lead_id": r.lead_id,
                "reason": r.reason,
                "priority": r.priority,
                "status": r.status,
                "assigned_owner": r.assigned_owner,
                "resolution_notes": r.resolution_notes,
                "resolution_history": r.resolution_history_json,
                "correlation_id": r.correlation_id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/api/reviews/{review_id}/resolve")
def resolve_review(
    review_id: int, body: ReviewResolveRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    item = db.get(HumanReviewItem, review_id)
    if not item:
        raise HTTPException(404, "Review not found")
    history = list(item.resolution_history_json or [])
    history.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "actor": body.actor,
            "notes": body.resolution_notes,
            "status": body.status.value,
            "corrected_score_label": body.corrected_score_label,
            "corrected_numerical_score": body.corrected_numerical_score,
        }
    )
    item.resolution_history_json = history
    item.resolution_notes = body.resolution_notes
    item.status = body.status.value
    item.assigned_owner = body.assigned_owner or item.assigned_owner
    item.resolved_at = datetime.now(timezone.utc)
    lead = db.get(Lead, item.lead_id)
    if lead and body.corrected_score_label is not None:
        lead.score_label = body.corrected_score_label
        if body.corrected_numerical_score is not None:
            lead.numerical_score = body.corrected_numerical_score
        lead.score_reason = (lead.score_reason or "") + f" | human correction: {body.resolution_notes}"
    db.commit()
    return {
        "id": item.id,
        "status": item.status,
        "resolution_notes": item.resolution_notes,
        "lead_id": item.lead_id,
    }


@router.get("/api/errors")
def list_errors(
    db: Session = Depends(get_db),
    status: str | None = "open",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    stmt = select(ErrorQueueItem)
    if status:
        stmt = stmt.where(ErrorQueueItem.resolution_status == status)
    rows = db.scalars(stmt.order_by(ErrorQueueItem.created_at.desc()).offset(offset).limit(limit)).all()
    return {
        "items": [
            {
                "id": r.id,
                "lead_id": r.lead_id,
                "webhook_event_id": r.webhook_event_id,
                "failed_stage": r.failed_stage,
                "error_category": r.error_category,
                "error_message": r.error_message,
                "retry_count": r.retry_count,
                "max_retries": r.max_retries,
                "retry_eligible": r.retry_eligible,
                "next_retry_at": r.next_retry_at.isoformat() if r.next_retry_at else None,
                "resolution_status": r.resolution_status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/api/errors/{error_id}/retry")
def retry_error(error_id: int, body: ErrorRetryRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    item = db.get(ErrorQueueItem, error_id)
    if not item:
        raise HTTPException(404, "Error not found")
    if not item.retry_eligible and not body.force:
        raise HTTPException(400, "Error is not retry-eligible (e.g. rate limit). Use force=true to override carefully.")
    if item.retry_count >= item.max_retries and not body.force:
        item.resolution_status = ErrorResolution.EXHAUSTED.value
        db.commit()
        raise HTTPException(400, "Max retries exhausted")

    item.retry_count += 1
    item.resolution_status = ErrorResolution.RETRYING.value
    # Exponential backoff schedule for next attempt metadata
    delay = min(300, 2**item.retry_count)
    item.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)

    # Controlled recovery: re-run CRM workflow for the webhook event if present
    result: dict[str, Any] | None = None
    if item.webhook_event_id is not None:
        from app.models.crm import WebhookEvent
        from app.agents.crm_workflow import run_crm_workflow
        from app.domain.enums import WebhookEventStatus

        event = db.get(WebhookEvent, item.webhook_event_id)
        if event is not None:
            if event.status == WebhookEventStatus.COMPLETED.value and not body.force:
                raise HTTPException(400, "Associated webhook already completed — refusing duplicate work")
            event.status = WebhookEventStatus.FAILED.value  # allow begin_or_get to recover
            db.commit()
            result = run_crm_workflow(
                source=event.source,
                payload=event.payload_json,
                qualify=True,
            )
            item.resolution_status = ErrorResolution.RESOLVED.value
            db.commit()
            return {"error_id": item.id, "resolution_status": item.resolution_status, "retry_result": result}

    item.resolution_status = ErrorResolution.OPEN.value
    db.commit()
    return {"error_id": item.id, "resolution_status": item.resolution_status, "message": "Marked for retry; no webhook payload to re-run"}


@router.get("/api/audit-logs")
def list_audit_logs(
    db: Session = Depends(get_db),
    lead_id: int | None = None,
    correlation_id: str | None = None,
    event_type: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    stmt = select(AuditLog)
    if lead_id is not None:
        stmt = stmt.where(AuditLog.lead_id == lead_id)
    if correlation_id:
        stmt = stmt.where(AuditLog.correlation_id == correlation_id)
    if event_type:
        stmt = stmt.where(AuditLog.event_type == event_type)
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)).all()
    return {
        "items": [
            {
                "id": r.id,
                "correlation_id": r.correlation_id,
                "lead_id": r.lead_id,
                "webhook_event_id": r.webhook_event_id,
                "event_type": r.event_type,
                "summary": r.summary,
                "payload": r.payload_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
        "note": "Payloads are PII-masked. Local synthetic-data demo — do not expose unauthenticated.",
    }
