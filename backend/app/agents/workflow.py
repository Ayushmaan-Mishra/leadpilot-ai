"""LangGraph qualification workflow (Phase 2).

Stages:
Capture → Normalise → Initial Guardrails → AI Qualification →
Schema Validation → Completeness Check → Qualification Result

Conditional paths: success, needs clarification, sensitive, opt-out,
LLM failure, schema validation failure.

CRM persistence, scoring, routing, and error queues are intentionally
deferred to Phase 3 — state is typed for those extensions.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from langgraph.graph import END, StateGraph

from app.agents.state import QualificationWorkflowState
from app.core.config import get_settings
from app.schemas.lead import LeadSource, NormalisedLead
from app.schemas.qualification import (
    GuardrailFlags,
    QualificationExtraction,
    QualificationResult,
    WorkflowOutcome,
)
from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload
from app.services.clarification import (
    build_clarifying_questions,
    derive_missing_critical,
    detect_language,
    merge_extraction,
)
from app.services.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    GeminiSchemaError,
    get_gemini_provider,
)
from app.services.guardrails import evaluate_guardrails
from app.services.lead_normaliser import normalise_instagram, normalise_website
from app.services.logging_utils import mask_mapping, mask_text
from app.services.qualification_agent import QualificationAgent

logger = logging.getLogger(__name__)


def _append_path(state: QualificationWorkflowState, node: str) -> list[str]:
    path = list(state.get("workflow_path") or [])
    path.append(node)
    return path


def capture_node(state: QualificationWorkflowState) -> dict[str, Any]:
    logger.info("capture raw_keys=%s", list((state.get("raw_payload") or {}).keys()))
    return {
        "workflow_path": _append_path(state, "capture"),
        "api_call_count": state.get("api_call_count") or 0,
        "error": None,
        "failure_reason": None,
    }


def normalise_node(state: QualificationWorkflowState) -> dict[str, Any]:
    source = (state.get("source") or "").lower()
    payload = state.get("raw_payload") or {}
    if state.get("lead") is not None:
        lead = state["lead"]
    elif source == LeadSource.INSTAGRAM.value:
        lead = normalise_instagram(InstagramWebhookPayload.model_validate(payload))
    elif source == LeadSource.WEBSITE.value:
        lead = normalise_website(WebsiteEnquiryPayload.model_validate(payload))
    else:
        raise ValueError(f"Unsupported source for normalisation: {source}")

    logger.info(
        "normalised lead event=%s source=%s",
        lead.external_event_id,
        lead.source.value,
    )
    return {
        "lead": lead,
        "workflow_path": _append_path(state, "normalise"),
    }


def guardrails_node(state: QualificationWorkflowState) -> dict[str, Any]:
    lead = state.get("lead")
    assert lead is not None
    flags = evaluate_guardrails(lead)
    logger.info("guardrails=%s", flags.model_dump())
    updates: dict[str, Any] = {
        "guardrails": flags,
        "workflow_path": _append_path(state, "initial_guardrails"),
    }
    if flags.opt_out_detected:
        updates["outcome"] = WorkflowOutcome.OPTED_OUT
        updates["failure_reason"] = "Lead opted out of contact"
    elif flags.sensitive_case:
        updates["outcome"] = WorkflowOutcome.SENSITIVE_HUMAN_REVIEW
        updates["failure_reason"] = "Sensitive case requires human review"
    return updates


def route_after_guardrails(
    state: QualificationWorkflowState,
) -> Literal["ai_qualification", "qualification_result"]:
    outcome = state.get("outcome")
    if outcome in {WorkflowOutcome.OPTED_OUT, WorkflowOutcome.SENSITIVE_HUMAN_REVIEW}:
        return "qualification_result"
    return "ai_qualification"


def ai_qualification_node(
    state: QualificationWorkflowState,
    *,
    provider: GeminiProvider | None = None,
) -> dict[str, Any]:
    lead = state.get("lead")
    assert lead is not None
    agent = QualificationAgent(provider=provider or get_gemini_provider())
    settings = get_settings()
    try:
        result = agent.extract(
            lead,
            prompt_version=settings.qualification_prompt_version,
            subsequent_reply=state.get("subsequent_reply"),
        )
        extraction = result.parsed
        assert isinstance(extraction, QualificationExtraction)
        if state.get("previous_extraction") is not None:
            extraction = merge_extraction(state["previous_extraction"], extraction)

        # Injection suspected: do not trust model-elevated intent alone
        guardrails = state.get("guardrails") or GuardrailFlags()
        if guardrails.prompt_injection_suspected:
            data = extraction.model_dump()
            data["purchase_intent"] = "unknown"
            data["extraction_confidence"] = min(float(extraction.extraction_confidence), 0.4)
            note = (extraction.notes or "") + " | injection_suspected_intent_suppressed"
            data["notes"] = note.strip(" |")
            extraction = QualificationExtraction.model_validate(data)

        # Merge model-detected sensitive/opt-out into guardrails for completeness path
        if extraction.opt_out_indicators:
            guardrails = guardrails.model_copy(
                update={
                    "opt_out_detected": True,
                    "reasons": list(guardrails.reasons) + ["llm_opt_out"],
                }
            )
        if extraction.sensitive_case_indicators:
            guardrails = guardrails.model_copy(
                update={
                    "sensitive_case": True,
                    "reasons": list(guardrails.reasons) + ["llm_sensitive"],
                }
            )

        return {
            "extraction": extraction,
            "guardrails": guardrails,
            "model_name": result.model_name,
            "prompt_version": result.prompt_version,
            "latency_ms": result.latency_ms,
            "token_usage": result.token_usage,
            "api_call_count": (state.get("api_call_count") or 0) + result.api_call_count,
            "schema_valid": True,
            "workflow_path": _append_path(state, "ai_qualification"),
            "error": None,
        }
    except GeminiSchemaError as exc:
        logger.error("Schema/LLM validation failure: %s", mask_text(str(exc)))
        return {
            "schema_valid": False,
            "outcome": WorkflowOutcome.SCHEMA_VALIDATION_FAILURE,
            "failure_reason": mask_text(str(exc)),
            "error": mask_text(str(exc)),
            "workflow_path": _append_path(state, "ai_qualification"),
        }
    except GeminiProviderError as exc:
        logger.error("LLM failure: %s", mask_text(str(exc)))
        return {
            "schema_valid": False,
            "outcome": WorkflowOutcome.LLM_FAILURE,
            "failure_reason": mask_text(str(exc)),
            "error": mask_text(str(exc)),
            "workflow_path": _append_path(state, "ai_qualification"),
        }


def route_after_qualification(
    state: QualificationWorkflowState,
) -> Literal["schema_validation", "qualification_result"]:
    outcome = state.get("outcome")
    if outcome in {
        WorkflowOutcome.LLM_FAILURE,
        WorkflowOutcome.SCHEMA_VALIDATION_FAILURE,
    }:
        return "qualification_result"
    return "schema_validation"


def schema_validation_node(state: QualificationWorkflowState) -> dict[str, Any]:
    extraction = state.get("extraction")
    path = _append_path(state, "schema_validation")
    if extraction is None:
        return {
            "schema_valid": False,
            "outcome": WorkflowOutcome.SCHEMA_VALIDATION_FAILURE,
            "failure_reason": "Missing extraction after AI qualification",
            "workflow_path": path,
        }
    # Re-validate to catch any merge issues
    try:
        QualificationExtraction.model_validate(extraction.model_dump())
        return {"schema_valid": True, "workflow_path": path}
    except Exception as exc:  # noqa: BLE001
        return {
            "schema_valid": False,
            "outcome": WorkflowOutcome.SCHEMA_VALIDATION_FAILURE,
            "failure_reason": mask_text(str(exc)),
            "workflow_path": path,
        }


def route_after_schema(
    state: QualificationWorkflowState,
) -> Literal["completeness_check", "qualification_result"]:
    if not state.get("schema_valid", False):
        return "qualification_result"
    guardrails = state.get("guardrails")
    if guardrails and guardrails.opt_out_detected:
        return "qualification_result"
    if guardrails and guardrails.sensitive_case:
        return "qualification_result"
    return "completeness_check"


def completeness_check_node(state: QualificationWorkflowState) -> dict[str, Any]:
    lead = state.get("lead")
    extraction = state.get("extraction")
    assert lead is not None and extraction is not None

    missing = derive_missing_critical(
        extraction,
        has_instagram=bool(lead.instagram_username or lead.source == LeadSource.INSTAGRAM),
        lead_email=lead.email,
        lead_phone=lead.phone,
    )
    # For Instagram DMs, contact via IG may be enough — remove contact if username present
    if lead.instagram_username and "contact" in missing:
        missing = [m for m in missing if m != "contact"]

    language = detect_language(
        lead.original_message + " " + (state.get("subsequent_reply") or ""),
        declared=extraction.language_detected
        if extraction.language_detected in {"en", "hi", "hinglish"}
        else None,
    )
    questions = build_clarifying_questions(missing, language=language)

    updates: dict[str, Any] = {
        "missing_critical": missing,
        "clarifying_questions": questions,
        "workflow_path": _append_path(state, "completeness_check"),
    }

    # If still missing critical info after a subsequent reply, score conservatively
    if missing and state.get("subsequent_reply"):
        updates["conservative"] = True
        data = extraction.model_dump()
        data["extraction_confidence"] = min(float(extraction.extraction_confidence), 0.45)
        data["notes"] = ((extraction.notes or "") + " | conservative_incomplete").strip(" |")
        updates["extraction"] = QualificationExtraction.model_validate(data)
        updates["outcome"] = WorkflowOutcome.QUALIFIED
        updates["clarifying_questions"] = []
    elif questions:
        updates["outcome"] = WorkflowOutcome.NEEDS_CLARIFICATION
        updates["conservative"] = False
    else:
        updates["outcome"] = WorkflowOutcome.QUALIFIED
        updates["conservative"] = False
    return updates


def qualification_result_node(state: QualificationWorkflowState) -> dict[str, Any]:
    path = _append_path(state, "qualification_result")
    guardrails = state.get("guardrails") or GuardrailFlags()
    outcome = state.get("outcome")

    if outcome is None:
        if guardrails.opt_out_detected:
            outcome = WorkflowOutcome.OPTED_OUT
        elif guardrails.sensitive_case:
            outcome = WorkflowOutcome.SENSITIVE_HUMAN_REVIEW
        elif not state.get("schema_valid", True):
            outcome = WorkflowOutcome.SCHEMA_VALIDATION_FAILURE
        else:
            outcome = WorkflowOutcome.HUMAN_REVIEW_REQUIRED

    # Ensure sensitive/opt-out outcomes win even if set late
    if guardrails.opt_out_detected:
        outcome = WorkflowOutcome.OPTED_OUT
    elif guardrails.sensitive_case and outcome not in {
        WorkflowOutcome.LLM_FAILURE,
        WorkflowOutcome.SCHEMA_VALIDATION_FAILURE,
    }:
        outcome = WorkflowOutcome.SENSITIVE_HUMAN_REVIEW

    # No clarifying questions for opted-out / sensitive
    questions = list(state.get("clarifying_questions") or [])
    if outcome in {WorkflowOutcome.OPTED_OUT, WorkflowOutcome.SENSITIVE_HUMAN_REVIEW}:
        questions = []

    return {
        "outcome": outcome,
        "clarifying_questions": questions,
        "workflow_path": path,
    }


def build_qualification_graph(provider: GeminiProvider | None = None):
    graph = StateGraph(QualificationWorkflowState)

    graph.add_node("capture", capture_node)
    graph.add_node("normalise", normalise_node)
    graph.add_node("initial_guardrails", guardrails_node)

    def _ai_node(state: QualificationWorkflowState) -> dict[str, Any]:
        return ai_qualification_node(state, provider=provider)

    graph.add_node("ai_qualification", _ai_node)
    graph.add_node("schema_validation", schema_validation_node)
    graph.add_node("completeness_check", completeness_check_node)
    graph.add_node("qualification_result", qualification_result_node)

    graph.set_entry_point("capture")
    graph.add_edge("capture", "normalise")
    graph.add_edge("normalise", "initial_guardrails")
    graph.add_conditional_edges(
        "initial_guardrails",
        route_after_guardrails,
        {
            "ai_qualification": "ai_qualification",
            "qualification_result": "qualification_result",
        },
    )
    graph.add_conditional_edges(
        "ai_qualification",
        route_after_qualification,
        {
            "schema_validation": "schema_validation",
            "qualification_result": "qualification_result",
        },
    )
    graph.add_conditional_edges(
        "schema_validation",
        route_after_schema,
        {
            "completeness_check": "completeness_check",
            "qualification_result": "qualification_result",
        },
    )
    graph.add_edge("completeness_check", "qualification_result")
    graph.add_edge("qualification_result", END)
    return graph.compile()


_compiled = None


def get_workflow(provider: GeminiProvider | None = None):
    global _compiled
    if provider is not None:
        return build_qualification_graph(provider=provider)
    if _compiled is None:
        _compiled = build_qualification_graph()
    return _compiled


def reset_workflow() -> None:
    global _compiled
    _compiled = None


def state_to_result(state: QualificationWorkflowState) -> QualificationResult:
    lead = state.get("lead")
    lead_dump = lead.model_dump(mode="json") if isinstance(lead, NormalisedLead) else {}
    if lead_dump:
        # Mask PII in returned lead raw_payload for safer API responses? Keep fields;
        # only mask in logs. API needs values for CRM later.
        pass

    return QualificationResult(
        outcome=state.get("outcome") or WorkflowOutcome.HUMAN_REVIEW_REQUIRED,
        lead=lead_dump,
        extraction=state.get("extraction"),
        guardrails=state.get("guardrails") or GuardrailFlags(),
        clarifying_questions=list(state.get("clarifying_questions") or []),
        conservative=bool(state.get("conservative")),
        failure_reason=state.get("failure_reason"),
        model_name=state.get("model_name"),
        prompt_version=state.get("prompt_version"),
        latency_ms=state.get("latency_ms"),
        token_usage=state.get("token_usage"),
        api_call_count=int(state.get("api_call_count") or 0),
        workflow_path=list(state.get("workflow_path") or []),
    )


def run_qualification(
    *,
    source: str,
    payload: dict[str, Any],
    subsequent_reply: str | None = None,
    previous_extraction: QualificationExtraction | None = None,
    lead: NormalisedLead | None = None,
    provider: GeminiProvider | None = None,
) -> QualificationResult:
    workflow = get_workflow(provider=provider)
    initial: QualificationWorkflowState = {
        "raw_payload": payload,
        "source": source,
        "lead": lead,
        "subsequent_reply": subsequent_reply,
        "previous_extraction": previous_extraction,
        "api_call_count": 0,
        "workflow_path": [],
    }
    logger.info(
        "Starting qualification source=%s payload=%s",
        source,
        mask_mapping(payload),
    )
    final_state = workflow.invoke(initial)
    return state_to_result(final_state)
