"""Clarification expiry processor — deterministic demo time advancement supported."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import LeadStatus, ReviewPriority, RoutingDecision
from app.models.crm import Lead
from app.models.phase4 import LeadConversationState
from app.schemas.qualification import QualificationExtraction
from app.services.crm import apply_score_to_lead, create_review, new_correlation_id, transition_lead_status, utcnow
from app.services.scoring import compute_automation_confidence, score_lead
from app.services.status_machine import InvalidStatusTransition


def process_expired_clarifications(
    db: Session,
    *,
    now: datetime | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Expire unanswered clarifications without real-time sleeps.

    Pass `now` (or use demo endpoint with as_of) to simulate elapsed time.
    """
    clock = now or utcnow()
    states = db.scalars(
        select(LeadConversationState).where(
            LeadConversationState.clarification_expires_at.is_not(None),
            LeadConversationState.clarification_expires_at <= clock,
        ).limit(limit)
    ).all()
    results = []
    for state in states:
        lead = db.get(Lead, state.lead_id)
        if lead is None or lead.opted_out:
            state.clarification_expires_at = None
            continue
        if lead.status not in {LeadStatus.AWAITING_CLARIFICATION.value, LeadStatus.FOLLOW_UP_SENT.value}:
            state.clarification_expires_at = None
            continue

        cid = new_correlation_id()
        extraction = None
        if lead.extracted_fields_json:
            try:
                extraction = QualificationExtraction.model_validate(lead.extracted_fields_json)
            except Exception:  # noqa: BLE001 — tolerate partial CRM field bags
                patched = {
                    "extraction_confidence": float(lead.confidence or 0.45),
                    "evidence": [],
                    **dict(lead.extracted_fields_json),
                }
                try:
                    extraction = QualificationExtraction.model_validate(patched)
                except Exception:  # noqa: BLE001
                    extraction = None
        auto_conf, _ = compute_automation_confidence(
            model_confidence=min(0.45, lead.confidence or 0.45),
            extraction=extraction,
            schema_valid=extraction is not None,
        )
        auto_conf = min(auto_conf, 0.45)
        score = score_lead(
            extraction,
            automation_confidence=auto_conf,
            needs_clarification=False,
            opted_out=False,
        )
        # Force conservative / human review for valuable but unanswered
        score.routing_decision = RoutingDecision.HUMAN_REVIEW
        score.overrides = list(score.overrides) + ["clarification_expired_conservative"]
        apply_score_to_lead(db, lead, score, correlation_id=cid)
        create_review(
            db,
            lead.id,
            reason="Clarification expired unanswered — conservative score / human review",
            priority=ReviewPriority.MEDIUM,
            correlation_id=cid,
        )
        try:
            transition_lead_status(db, lead, LeadStatus.HUMAN_REVIEW, correlation_id=cid, reason="clarification_expired")
        except InvalidStatusTransition:
            lead.status = LeadStatus.HUMAN_REVIEW.value
        state.clarification_expires_at = None
        lead.clarification_expires_at = None
        results.append({"lead_id": lead.id, "score_label": score.score_label.value, "confidence": auto_conf})
    db.commit()
    return results


def demo_expire_lead_clarification(db: Session, lead_id: int) -> dict[str, Any]:
    """Force clarification expiry for a lead as if 24h passed."""
    state = db.scalar(
        select(LeadConversationState).where(LeadConversationState.lead_id == lead_id)
    )
    lead = db.get(Lead, lead_id)
    if not state or not lead:
        return {"ok": False, "error": "not_found"}
    past = utcnow() - timedelta(minutes=1)
    state.clarification_expires_at = past
    lead.clarification_expires_at = past
    db.commit()
    return {"ok": True, "processed": process_expired_clarifications(db, now=utcnow())}
