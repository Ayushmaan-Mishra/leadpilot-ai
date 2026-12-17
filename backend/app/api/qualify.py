"""Reusable qualification API (initial + subsequent replies)."""

from __future__ import annotations

import logging
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agents.workflow import run_qualification
from app.core.config import get_settings
from app.schemas.lead import LeadSource, NormalisedLead
from app.schemas.qualification import QualificationExtraction, QualificationResult
from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload
from app.services.lead_normaliser import normalise_instagram, normalise_website
from app.services.logging_utils import mask_text

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/qualify", tags=["qualification"])


class QualifyRequest(BaseModel):
    source: LeadSource
    payload: dict = Field(..., description="Raw Instagram or website payload")
    subsequent_reply: str | None = Field(
        default=None,
        description="Optional customer reply answering clarifying questions",
    )
    previous_extraction: QualificationExtraction | None = None
    prompt_version: str | None = Field(
        default=None,
        description="Override QUALIFICATION_PROMPT_VERSION (v1 or v2)",
    )


class QualifyFromLeadRequest(BaseModel):
    lead: NormalisedLead
    subsequent_reply: str | None = None
    previous_extraction: QualificationExtraction | None = None
    prompt_version: str | None = None


def _normalise_prompt_version(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if cleaned in {"1", "v1"}:
        return "v1"
    if cleaned in {"2", "v2"}:
        return "v2"
    raise HTTPException(status_code=400, detail="prompt_version must be v1 or v2")


@contextmanager
def _temporary_prompt_version(version: str | None):
    if not version:
        yield
        return
    settings = get_settings()
    original = settings.qualification_prompt_version
    object.__setattr__(settings, "qualification_prompt_version", version)
    try:
        yield
    finally:
        object.__setattr__(settings, "qualification_prompt_version", original)


@router.post("", response_model=QualificationResult)
def qualify_lead(body: QualifyRequest) -> QualificationResult:
    version = _normalise_prompt_version(body.prompt_version)
    with _temporary_prompt_version(version):
        return run_qualification(
            source=body.source.value,
            payload=body.payload,
            subsequent_reply=body.subsequent_reply,
            previous_extraction=body.previous_extraction,
        )


@router.post("/lead", response_model=QualificationResult)
def qualify_normalised_lead(body: QualifyFromLeadRequest) -> QualificationResult:
    logger.info(
        "qualify normalised lead id=%s msg=%s",
        body.lead.external_event_id,
        mask_text(body.lead.original_message),
    )
    version = _normalise_prompt_version(body.prompt_version)
    with _temporary_prompt_version(version):
        return run_qualification(
            source=body.lead.source.value,
            payload=body.lead.raw_payload or body.lead.model_dump(mode="json"),
            subsequent_reply=body.subsequent_reply,
            previous_extraction=body.previous_extraction,
            lead=body.lead,
        )


@router.post("/reply", response_model=QualificationResult)
def qualify_with_reply(body: QualifyFromLeadRequest) -> QualificationResult:
    """Explicit subsequent-reply path for clarification workflow."""
    if not body.subsequent_reply:
        raise HTTPException(status_code=400, detail="subsequent_reply is required")
    return qualify_normalised_lead(body)


@router.post("/normalise/instagram", response_model=NormalisedLead)
def normalise_ig(payload: InstagramWebhookPayload) -> NormalisedLead:
    return normalise_instagram(payload)


@router.post("/normalise/website", response_model=NormalisedLead)
def normalise_web(payload: WebsiteEnquiryPayload) -> NormalisedLead:
    return normalise_website(payload)
