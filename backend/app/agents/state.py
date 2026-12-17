"""Typed LangGraph state for Phase 2 qualification workflow."""

from __future__ import annotations

from typing import Any, TypedDict

from app.schemas.lead import NormalisedLead
from app.schemas.qualification import (
    ClarificationQuestion,
    GuardrailFlags,
    QualificationExtraction,
    WorkflowOutcome,
)


class QualificationWorkflowState(TypedDict, total=False):
    # Capture / normalise
    raw_payload: dict[str, Any]
    source: str
    lead: NormalisedLead | None
    subsequent_reply: str | None
    previous_extraction: QualificationExtraction | None

    # Guardrails
    guardrails: GuardrailFlags | None

    # AI qualification
    extraction: QualificationExtraction | None
    model_name: str | None
    prompt_version: str | None
    latency_ms: float | None
    token_usage: dict[str, int | None] | None
    api_call_count: int

    # Validation / completeness
    schema_valid: bool
    missing_critical: list[str]
    clarifying_questions: list[ClarificationQuestion]
    conservative: bool

    # Result
    outcome: WorkflowOutcome | None
    failure_reason: str | None
    workflow_path: list[str]
    error: str | None
