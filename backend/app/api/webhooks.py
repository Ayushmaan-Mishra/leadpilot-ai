"""Lead capture webhooks — Instagram-style and website-style (Phase 3 CRM pipeline)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.agents.crm_workflow import run_crm_workflow
from app.schemas.lead import LeadSource, NormalisedLead
from app.schemas.qualification import GuardrailFlags, QualificationExtraction
from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload
from app.services.lead_normaliser import normalise_instagram, normalise_website
from app.services.logging_utils import mask_mapping

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


def _wrap_response(
    *,
    source: str,
    payload: dict[str, Any],
    normalised: NormalisedLead,
    qualify: bool,
) -> dict[str, Any]:
    result = run_crm_workflow(source=source, payload=payload, qualify=qualify)
    if result.get("outcome") == "idempotency_conflict" or result.get("conflict_reason"):
        raise HTTPException(
            status_code=409,
            detail={
                "message": result.get("conflict_reason") or "Idempotency conflict",
                "result": result,
            },
        )

    extraction = None
    if result.get("extraction"):
        extraction = QualificationExtraction.model_validate(result["extraction"])

    guardrails = GuardrailFlags()
    if result.get("guardrails"):
        guardrails = GuardrailFlags.model_validate(result["guardrails"])

    score = result.get("score") or {}
    idempotent = bool(result.get("idempotent_replay"))
    # On replay, do not report prior Gemini usage as new calls
    api_calls = 0 if idempotent else (result.get("api_call_count") or 0)
    qualification_outcome = result.get("qualification_outcome")
    return {
        "outcome": qualification_outcome
        or (score.get("score_label") and "scored")
        or ("idempotent_replay" if idempotent else "processed"),
        "qualification_outcome": qualification_outcome,
        "lead": result.get("lead"),
        "lead_id": result.get("lead_id"),
        "normalised_lead": normalised.model_dump(mode="json"),
        "extraction": extraction.model_dump(mode="json") if extraction else None,
        "guardrails": guardrails.model_dump(),
        "clarifying_questions": result.get("clarifying_questions") or [],
        "score": score,
        "routing_decision": result.get("routing_decision"),
        "automation_confidence": result.get("automation_confidence"),
        "confidence_factors": result.get("confidence_factors") or [],
        "model_name": result.get("model_name"),
        "prompt_version": result.get("prompt_version"),
        "latency_ms": result.get("latency_ms"),
        "token_usage": result.get("token_usage"),
        "api_call_count": api_calls,
        "gemini_calls_recorded": result.get("gemini_calls_recorded")
        or result.get("api_call_count")
        or 0,
        "idempotent_replay": idempotent,
        "webhook_event_id": result.get("webhook_event_id"),
        "workflow_path": result.get("workflow_path") or [],
        "identity_matched_on": result.get("identity_matched_on") or [],
        "executed_actions": result.get("executed_actions") or [],
        "correlation_id": result.get("correlation_id"),
        "error": result.get("error"),
        "failure_reason": result.get("error"),
    }


@router.post("/instagram")
def instagram_webhook(
    payload: InstagramWebhookPayload,
    qualify: bool = Query(
        default=True,
        description="When true, run Gemini qualification after CRM persistence.",
    ),
) -> dict[str, Any]:
    logger.info("instagram webhook payload=%s", mask_mapping(payload.model_dump(mode="json")))
    lead = normalise_instagram(payload)
    return _wrap_response(
        source=LeadSource.INSTAGRAM.value,
        payload=payload.model_dump(mode="json"),
        normalised=lead,
        qualify=qualify,
    )


@router.post("/website")
def website_webhook(
    payload: WebsiteEnquiryPayload,
    qualify: bool = Query(
        default=True,
        description="When true, run Gemini qualification after CRM persistence.",
    ),
) -> dict[str, Any]:
    logger.info("website webhook payload=%s", mask_mapping(payload.model_dump(mode="json")))
    lead = normalise_website(payload)
    return _wrap_response(
        source=LeadSource.WEBSITE.value,
        payload=payload.model_dump(mode="json"),
        normalised=lead,
        qualify=qualify,
    )
