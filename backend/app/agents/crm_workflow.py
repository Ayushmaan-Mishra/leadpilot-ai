"""Phase 3 persistent CRM LangGraph workflow.

Capture → Normalise → Idempotency Check → Identity Resolution → Guardrails →
Qualification → CRM Persistence → Deterministic Scoring → Routing Decision → Audit

Leads are persisted before Gemini calls so failures remain recoverable.
Outbound messaging / meeting booking are deferred to Phase 4 (routing decisions only).
"""

from __future__ import annotations

import logging
from typing import Any, Literal, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core import database as db_module
from app.domain.enums import (
    ErrorCategory,
    LeadStatus,
    ReviewPriority,
    RoutingDecision,
)
from app.models.crm import Lead, WebhookEvent
from app.services.audit import write_audit
from app.services.crm import add_activity
from app.schemas.lead import LeadSource, NormalisedLead
from app.schemas.qualification import (
    GuardrailFlags,
    QualificationExtraction,
    WorkflowOutcome,
)
from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload
from app.services.clarification import (
    build_clarifying_questions,
    derive_missing_critical,
    detect_language,
    merge_extraction,
)
from app.services.crm import (
    apply_qualification_to_lead,
    apply_score_to_lead,
    begin_or_get_webhook_event,
    complete_webhook_event,
    create_or_merge_lead,
    create_review,
    enqueue_error,
    fail_webhook_event,
    lead_to_dict,
    mark_opted_out,
    new_correlation_id,
    transition_lead_status,
    utcnow,
)
from app.services.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    GeminiRateLimitError,
    GeminiSchemaError,
    GeminiTimeoutError,
    get_gemini_provider,
)
from app.services.guardrails import evaluate_guardrails
from app.services.identity import resolve_identity
from app.services.lead_normaliser import normalise_instagram, normalise_website
from app.services.logging_utils import mask_mapping, mask_text
from app.services.qualification_agent import QualificationAgent
from app.services.scoring import (
    AUTOMATION_CONFIDENCE_THRESHOLD,
    compute_automation_confidence,
    score_lead,
)
from app.services.status_machine import InvalidStatusTransition

logger = logging.getLogger(__name__)


class CRMWorkflowState(TypedDict, total=False):
    raw_payload: dict[str, Any]
    source: str
    qualify: bool
    subsequent_reply: str | None
    previous_extraction: QualificationExtraction | None
    correlation_id: str
    normalised: NormalisedLead | None
    webhook_event_id: int | None
    idempotent_replay: bool
    conflict_reason: str | None
    lead_id: int | None
    identity_conflict: bool
    identity_matched_on: list[str]
    guardrails: GuardrailFlags | None
    extraction: QualificationExtraction | None
    qualification_outcome: str | None
    model_name: str | None
    prompt_version: str | None
    latency_ms: float | None
    token_usage: dict[str, int | None] | None
    api_call_count: int
    automation_confidence: float | None
    confidence_factors: list[str]
    score_result: dict[str, Any] | None
    clarifying_questions: list[dict[str, Any]]
    routing_decision: str | None
    executed_actions: list[dict[str, Any]]
    workflow_path: list[str]
    result: dict[str, Any] | None
    error: str | None
    skipped_gemini: bool


def _path(state: CRMWorkflowState, node: str) -> list[str]:
    path = list(state.get("workflow_path") or [])
    path.append(node)
    return path


def capture_node(state: CRMWorkflowState) -> dict[str, Any]:
    return {
        "correlation_id": state.get("correlation_id") or new_correlation_id(),
        "workflow_path": _path(state, "capture"),
        "api_call_count": state.get("api_call_count") or 0,
        "skipped_gemini": False,
        "idempotent_replay": False,
        "error": None,
    }


def normalise_node(state: CRMWorkflowState) -> dict[str, Any]:
    source = (state.get("source") or "").lower()
    payload = state.get("raw_payload") or {}
    if source == LeadSource.INSTAGRAM.value:
        normalised = normalise_instagram(InstagramWebhookPayload.model_validate(payload))
    elif source == LeadSource.WEBSITE.value:
        normalised = normalise_website(WebsiteEnquiryPayload.model_validate(payload))
    else:
        raise ValueError(f"Unsupported source: {source}")
    return {"normalised": normalised, "workflow_path": _path(state, "normalise")}


def idempotency_node(state: CRMWorkflowState) -> dict[str, Any]:
    normalised = state["normalised"]
    assert normalised is not None
    db = db_module.SessionLocal()
    try:
        event, is_completed, conflict = begin_or_get_webhook_event(
            db,
            source=normalised.source.value,
            external_event_id=normalised.external_event_id,
            payload=state.get("raw_payload") or {},
            correlation_id=state.get("correlation_id"),
        )
        updates: dict[str, Any] = {
            "webhook_event_id": event.id,
            "correlation_id": event.correlation_id,
            "conflict_reason": conflict,
            "workflow_path": _path(state, "idempotency_check"),
        }
        if conflict:
            updates["error"] = conflict
            updates["result"] = {
                "outcome": "idempotency_conflict",
                "conflict_reason": conflict,
                "webhook_event_id": event.id,
                "idempotent_replay": False,
            }
            return updates
        if is_completed:
            updates["idempotent_replay"] = True
            updates["skipped_gemini"] = True
            updates["lead_id"] = event.lead_id
            updates["result"] = {
                **(event.result_json or {}),
                "idempotent_replay": True,
                "webhook_event_id": event.id,
                "gemini_calls_recorded": event.gemini_calls,
            }
            updates["api_call_count"] = 0
        return updates
    finally:
        db.close()


def route_after_idempotency(
    state: CRMWorkflowState,
) -> Literal["identity_resolution", "audit"]:
    if state.get("idempotent_replay") or state.get("conflict_reason"):
        return "audit"
    return "identity_resolution"


def identity_resolution_node(state: CRMWorkflowState) -> dict[str, Any]:
    normalised = state["normalised"]
    assert normalised is not None
    db = db_module.SessionLocal()
    try:
        match = resolve_identity(db, normalised)
        lead = create_or_merge_lead(
            db,
            normalised,
            correlation_id=state["correlation_id"],
            match_lead=None if match.conflict else match.lead,
        )
        # Persist before risky external processing
        if lead.status == LeadStatus.NEW.value:
            try:
                transition_lead_status(
                    db,
                    lead,
                    LeadStatus.QUALIFYING,
                    correlation_id=state["correlation_id"],
                    reason="Entering qualification",
                )
            except InvalidStatusTransition:
                pass

        event = db.get(WebhookEvent, state["webhook_event_id"])
        if event is not None:
            event.lead_id = lead.id

        identity_conflict = match.conflict
        if identity_conflict:
            create_review(
                db,
                lead.id,
                reason=match.conflict_reason or "Identity conflict",
                priority=ReviewPriority.HIGH,
                correlation_id=state["correlation_id"],
            )
            try:
                transition_lead_status(
                    db,
                    lead,
                    LeadStatus.HUMAN_REVIEW,
                    correlation_id=state["correlation_id"],
                    reason="Identity conflict",
                )
            except InvalidStatusTransition:
                lead.status = LeadStatus.HUMAN_REVIEW.value

        db.commit()
        return {
            "lead_id": lead.id,
            "identity_conflict": identity_conflict,
            "identity_matched_on": match.matched_on,
            "workflow_path": _path(state, "identity_resolution"),
        }
    except SQLAlchemyError:
        db.rollback()
        raise
    finally:
        db.close()


def guardrails_node(state: CRMWorkflowState) -> dict[str, Any]:
    normalised = state["normalised"]
    assert normalised is not None
    flags = evaluate_guardrails(normalised)
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, state["lead_id"])
        assert lead is not None
        if lead.opted_out or flags.opt_out_detected:
            mark_opted_out(db, lead, correlation_id=state["correlation_id"])
            flags = flags.model_copy(update={"opt_out_detected": True})
        elif flags.sensitive_case:
            create_review(
                db,
                lead.id,
                reason="; ".join(flags.reasons) or "Sensitive case",
                priority=ReviewPriority.CRITICAL,
                correlation_id=state["correlation_id"],
            )
            try:
                transition_lead_status(
                    db,
                    lead,
                    LeadStatus.HUMAN_REVIEW,
                    correlation_id=state["correlation_id"],
                    reason="Sensitive case",
                )
            except InvalidStatusTransition:
                lead.status = LeadStatus.HUMAN_REVIEW.value
        elif flags.prompt_injection_suspected:
            create_review(
                db,
                lead.id,
                reason="Prompt-injection attempt requires review",
                priority=ReviewPriority.HIGH,
                correlation_id=state["correlation_id"],
            )
        db.commit()
    finally:
        db.close()
    return {"guardrails": flags, "workflow_path": _path(state, "guardrails")}


def route_after_guardrails(
    state: CRMWorkflowState,
) -> Literal["qualification", "scoring"]:
    if not state.get("qualify", True):
        return "scoring"
    flags = state.get("guardrails")
    if flags and flags.opt_out_detected:
        return "scoring"  # skip Gemini; score/routing will suppress
    if flags and flags.sensitive_case:
        return "scoring"  # skip Gemini for sensitive — human review already opened
    return "qualification"


def qualification_node(
    state: CRMWorkflowState,
    *,
    provider: GeminiProvider | None = None,
) -> dict[str, Any]:
    normalised = state["normalised"]
    assert normalised is not None
    settings = get_settings()
    agent = QualificationAgent(provider=provider or get_gemini_provider())
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, state["lead_id"])
        assert lead is not None
        try:
            result = agent.extract(
                normalised,
                prompt_version=settings.qualification_prompt_version,
                subsequent_reply=state.get("subsequent_reply"),
            )
            extraction = result.parsed
            assert isinstance(extraction, QualificationExtraction)
            if state.get("previous_extraction") is not None:
                extraction = merge_extraction(state["previous_extraction"], extraction)

            guardrails = state.get("guardrails") or GuardrailFlags()
            if guardrails.prompt_injection_suspected:
                # Do not rewrite commercial fields. Confidence is capped so automation
                # does not treat an injected instruction as high-certainty evidence.
                data = extraction.model_dump()
                data["extraction_confidence"] = min(float(extraction.extraction_confidence), 0.4)
                extraction = QualificationExtraction.model_validate(data)

            evidence_warnings = list((result.metadata or {}).get("evidence_warnings") or [])
            auto_conf, factors = compute_automation_confidence(
                model_confidence=extraction.extraction_confidence,
                extraction=extraction,
                evidence_warnings=evidence_warnings,
                schema_valid=True,
                identity_uncertain=bool(state.get("identity_conflict")),
            )

            # Completeness / clarification
            missing = derive_missing_critical(
                extraction,
                has_instagram=bool(normalised.instagram_username or normalised.source == LeadSource.INSTAGRAM),
                lead_email=normalised.email or lead.email,
                lead_phone=normalised.phone or lead.phone,
            )
            if normalised.instagram_username and "contact" in missing:
                missing = [m for m in missing if m != "contact"]
            language = detect_language(
                normalised.original_message + " " + (state.get("subsequent_reply") or ""),
                declared=extraction.language_detected
                if extraction.language_detected in {"en", "hi", "hinglish"}
                else None,
            )
            questions = build_clarifying_questions(missing, language=language)
            outcome = WorkflowOutcome.QUALIFIED.value
            if questions and not state.get("subsequent_reply"):
                outcome = WorkflowOutcome.NEEDS_CLARIFICATION.value
            elif missing and state.get("subsequent_reply"):
                data = extraction.model_dump()
                data["extraction_confidence"] = min(float(extraction.extraction_confidence), 0.45)
                extraction = QualificationExtraction.model_validate(data)
                questions = []
                auto_conf = min(auto_conf, 0.45)
                factors.append("conservative_after_incomplete_reply")

            apply_qualification_to_lead(
                db,
                lead,
                extraction,
                webhook_event_id=state.get("webhook_event_id"),
                correlation_id=state["correlation_id"],
                prompt_version=result.prompt_version,
                model_name=result.model_name,
                outcome=outcome,
                automation_confidence=auto_conf,
                model_confidence=extraction.extraction_confidence,
                latency_ms=result.latency_ms,
                token_usage=result.token_usage,
                api_call_count=result.api_call_count,
                success=True,
                failure_reason=None,
            )
            if questions:
                try:
                    transition_lead_status(
                        db,
                        lead,
                        LeadStatus.AWAITING_CLARIFICATION,
                        correlation_id=state["correlation_id"],
                    )
                except InvalidStatusTransition:
                    lead.status = LeadStatus.AWAITING_CLARIFICATION.value
                create_review(
                    db,
                    lead.id,
                    reason="Potentially valuable but incomplete — awaiting clarification",
                    priority=ReviewPriority.MEDIUM,
                    correlation_id=state["correlation_id"],
                )

            event = db.get(WebhookEvent, state["webhook_event_id"])
            if event is not None:
                event.gemini_calls = (event.gemini_calls or 0) + result.api_call_count

            db.commit()
            return {
                "extraction": extraction,
                "qualification_outcome": outcome,
                "model_name": result.model_name,
                "prompt_version": result.prompt_version,
                "latency_ms": result.latency_ms,
                "token_usage": result.token_usage,
                "api_call_count": (state.get("api_call_count") or 0) + result.api_call_count,
                "automation_confidence": auto_conf,
                "confidence_factors": factors,
                "clarifying_questions": [q.model_dump() for q in questions],
                "workflow_path": _path(state, "qualification"),
            }
        except (GeminiSchemaError, GeminiRateLimitError, GeminiTimeoutError, GeminiProviderError) as exc:
            category = ErrorCategory.WORKFLOW
            if isinstance(exc, GeminiRateLimitError):
                category = ErrorCategory.LLM_RATE_LIMIT
            elif isinstance(exc, GeminiTimeoutError):
                category = ErrorCategory.LLM_TIMEOUT
            elif isinstance(exc, GeminiSchemaError):
                category = ErrorCategory.SCHEMA_VALIDATION
            elif "malformed" in str(exc).lower():
                category = ErrorCategory.LLM_MALFORMED

            apply_qualification_to_lead(
                db,
                lead,
                None,
                webhook_event_id=state.get("webhook_event_id"),
                correlation_id=state["correlation_id"],
                prompt_version=None,
                model_name=get_settings().gemini_model,
                outcome=WorkflowOutcome.LLM_FAILURE.value,
                automation_confidence=0.0,
                model_confidence=None,
                latency_ms=None,
                token_usage=None,
                api_call_count=0,
                success=False,
                failure_reason=mask_text(str(exc)),
            )
            enqueue_error(
                db,
                failed_stage="qualification",
                error_category=category,
                error_message=str(exc),
                lead_id=lead.id,
                webhook_event_id=state.get("webhook_event_id"),
                correlation_id=state["correlation_id"],
                retry_eligible=category != ErrorCategory.LLM_RATE_LIMIT,
            )
            create_review(
                db,
                lead.id,
                reason="Unrecoverable or failed qualification — human review",
                priority=ReviewPriority.HIGH,
                correlation_id=state["correlation_id"],
            )
            try:
                transition_lead_status(
                    db,
                    lead,
                    LeadStatus.ERROR,
                    correlation_id=state["correlation_id"],
                    reason=mask_text(str(exc)),
                )
            except InvalidStatusTransition:
                lead.status = LeadStatus.ERROR.value
            db.commit()
            return {
                "extraction": None,
                "qualification_outcome": WorkflowOutcome.LLM_FAILURE.value,
                "automation_confidence": 0.0,
                "confidence_factors": ["qualification_failed"],
                "error": mask_text(str(exc)),
                "clarifying_questions": [],
                "workflow_path": _path(state, "qualification"),
            }
    finally:
        db.close()


def scoring_node(state: CRMWorkflowState) -> dict[str, Any]:
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, state["lead_id"])
        assert lead is not None
        guardrails = state.get("guardrails") or GuardrailFlags()
        extraction = state.get("extraction")
        auto_conf = state.get("automation_confidence")
        if auto_conf is None:
            auto_conf, factors = compute_automation_confidence(
                model_confidence=extraction.extraction_confidence if extraction else None,
                extraction=extraction,
                schema_valid=extraction is not None,
                identity_uncertain=bool(state.get("identity_conflict")),
            )
        else:
            factors = list(state.get("confidence_factors") or [])

        # Detect non-commercial / student from extraction or message
        spam = False
        if extraction and extraction.service_fit and extraction.service_fit.value == "out_of_scope":
            spam = True
        msg = (state["normalised"].original_message if state.get("normalised") else "") or ""
        lower_msg = msg.lower()
        if "homework" in lower_msg or ("student" in lower_msg and "free" in lower_msg):
            spam = True

        needs_clarification = (state.get("qualification_outcome") == WorkflowOutcome.NEEDS_CLARIFICATION.value) or bool(
            state.get("clarifying_questions")
        )
        score = score_lead(
            extraction,
            automation_confidence=auto_conf,
            needs_clarification=needs_clarification,
            opted_out=bool(lead.opted_out or (guardrails and guardrails.opt_out_detected)),
            sensitive=bool(guardrails and guardrails.sensitive_case),
            prompt_injection=bool(guardrails and guardrails.prompt_injection_suspected),
            spam_or_noncommercial=spam,
        )

        # Low confidence → human review, except opt-out / park / clarification paths
        if (
            auto_conf < AUTOMATION_CONFIDENCE_THRESHOLD
            and not lead.opted_out
            and score.routing_decision
            not in {
                RoutingDecision.SUPPRESS_OPTED_OUT,
                RoutingDecision.PARK,
                RoutingDecision.ASK_CLARIFICATION,
                RoutingDecision.SUPPRESS_COMMUNICATION,
            }
        ):
            score.routing_decision = RoutingDecision.HUMAN_REVIEW
            if "low_confidence_forces_human_review" not in score.overrides:
                score.overrides.append("low_confidence_forces_human_review")
            create_review(
                db,
                lead.id,
                reason=f"Low automation confidence ({auto_conf:.2f} < {AUTOMATION_CONFIDENCE_THRESHOLD})",
                priority=ReviewPriority.HIGH,
                correlation_id=state["correlation_id"],
            )

        apply_score_to_lead(db, lead, score, correlation_id=state["correlation_id"])

        # Status after scoring
        if lead.opted_out:
            pass
        elif score.routing_decision == RoutingDecision.HUMAN_REVIEW or guardrails.sensitive_case:
            try:
                if lead.status not in {LeadStatus.HUMAN_REVIEW.value, LeadStatus.OPTED_OUT.value, LeadStatus.ERROR.value}:
                    transition_lead_status(
                        db, lead, LeadStatus.HUMAN_REVIEW, correlation_id=state["correlation_id"]
                    )
            except InvalidStatusTransition:
                lead.status = LeadStatus.HUMAN_REVIEW.value
        elif needs_clarification:
            try:
                if lead.status != LeadStatus.AWAITING_CLARIFICATION.value:
                    transition_lead_status(
                        db,
                        lead,
                        LeadStatus.AWAITING_CLARIFICATION,
                        correlation_id=state["correlation_id"],
                    )
            except InvalidStatusTransition:
                pass
        elif not score.scoring_unavailable:
            try:
                if lead.status in {
                    LeadStatus.QUALIFYING.value,
                    LeadStatus.NEW.value,
                    LeadStatus.AWAITING_CLARIFICATION.value,
                    LeadStatus.HUMAN_REVIEW.value,
                } or lead.status == LeadStatus.ERROR.value:
                    # From ERROR we can go HUMAN_REVIEW already handled; scored path:
                    if lead.status != LeadStatus.ERROR.value:
                        transition_lead_status(
                            db, lead, LeadStatus.SCORED, correlation_id=state["correlation_id"]
                        )
            except InvalidStatusTransition:
                if lead.status not in {LeadStatus.OPTED_OUT.value, LeadStatus.HUMAN_REVIEW.value}:
                    lead.status = LeadStatus.SCORED.value

        db.commit()
        return {
            "score_result": {
                "numerical_score": score.numerical_score,
                "score_label": score.score_label.value,
                "reason": score.reason,
                "signals": score.signals_dict(),
                "confidence": score.confidence,
                "rubric_version": score.rubric_version,
                "routing_decision": score.routing_decision.value,
                "overrides": score.overrides,
                "scoring_unavailable": score.scoring_unavailable,
                "evidence": score.evidence,
            },
            "routing_decision": score.routing_decision.value,
            "automation_confidence": auto_conf,
            "confidence_factors": factors,
            "workflow_path": _path(state, "deterministic_scoring"),
        }
    finally:
        db.close()


def routing_node(state: CRMWorkflowState) -> dict[str, Any]:
    """Phase 4: execute routing decisions via deterministic action engine (not Gemini)."""
    decision = state.get("routing_decision") or RoutingDecision.NO_ACTION.value
    db = db_module.SessionLocal()
    executed: list[dict] = []
    try:
        lead = db.get(Lead, state["lead_id"])
        if lead is not None:
            add_activity(
                db,
                lead.id,
                activity_type="routing_decision",
                summary=f"Routing decision: {decision}",
                details={
                    "decision": decision,
                    "clarifying_questions": state.get("clarifying_questions") or [],
                    "demo_mode": True,
                },
                correlation_id=state["correlation_id"],
            )
            from app.services.actions import route_decision_to_actions

            score_label = (state.get("score_result") or {}).get("score_label")
            actions = route_decision_to_actions(
                db,
                lead,
                decision,
                correlation_id=state["correlation_id"],
                webhook_event_id=state.get("webhook_event_id"),
                clarifying_questions=state.get("clarifying_questions") or [],
                score_label=score_label,
            )
            executed = [
                {"action_id": a.id, "action_type": a.action_type, "status": a.status}
                for a in actions
            ]
            write_audit(
                db,
                correlation_id=state["correlation_id"],
                event_type="recommended_action",
                summary=f"Action executed for: {decision}",
                lead_id=lead.id,
                webhook_event_id=state.get("webhook_event_id"),
                payload={"decision": decision, "phase": 4, "executed": True, "actions": executed},
            )
            db.commit()
    finally:
        db.close()
    return {
        "workflow_path": _path(state, "routing_decision"),
        "executed_actions": executed,
    }


def audit_node(state: CRMWorkflowState) -> dict[str, Any]:
    db = db_module.SessionLocal()
    try:
        if state.get("idempotent_replay") or state.get("conflict_reason"):
            write_audit(
                db,
                correlation_id=state["correlation_id"],
                event_type="workflow_complete",
                summary="Idempotent replay or conflict — no new work",
                lead_id=state.get("lead_id"),
                webhook_event_id=state.get("webhook_event_id"),
                payload={
                    "idempotent_replay": state.get("idempotent_replay"),
                    "conflict": state.get("conflict_reason"),
                },
            )
            db.commit()
            return {
                "workflow_path": _path(state, "audit"),
                "result": state.get("result"),
            }

        lead = db.get(Lead, state.get("lead_id"))
        event = db.get(WebhookEvent, state.get("webhook_event_id"))
        result = {
            "correlation_id": state.get("correlation_id"),
            "lead": lead_to_dict(lead) if lead else None,
            "lead_id": lead.id if lead else None,
            "webhook_event_id": event.id if event else None,
            "idempotent_replay": False,
            "skipped_gemini": state.get("skipped_gemini", False),
            "api_call_count": state.get("api_call_count") or 0,
            "model_name": state.get("model_name"),
            "prompt_version": state.get("prompt_version"),
            "latency_ms": state.get("latency_ms"),
            "token_usage": state.get("token_usage"),
            "qualification_outcome": state.get("qualification_outcome"),
            "extraction": state["extraction"].model_dump(mode="json") if state.get("extraction") else None,
            "guardrails": state["guardrails"].model_dump() if state.get("guardrails") else None,
            "score": state.get("score_result"),
            "routing_decision": state.get("routing_decision"),
            "executed_actions": state.get("executed_actions") or [],
            "clarifying_questions": state.get("clarifying_questions") or [],
            "automation_confidence": state.get("automation_confidence"),
            "confidence_factors": state.get("confidence_factors") or [],
            "identity_matched_on": state.get("identity_matched_on") or [],
            "identity_conflict": state.get("identity_conflict", False),
            "workflow_path": _path(state, "audit"),
            "error": state.get("error"),
        }
        if event is not None:
            if state.get("error") and not state.get("score_result"):
                fail_webhook_event(db, event, error_message=state["error"], lead_id=lead.id if lead else None)
            else:
                complete_webhook_event(
                    db,
                    event,
                    lead_id=lead.id if lead else None,
                    result=result,
                    gemini_calls=state.get("api_call_count") or 0,
                )
        write_audit(
            db,
            correlation_id=state["correlation_id"],
            event_type="workflow_complete",
            summary="CRM workflow completed",
            lead_id=lead.id if lead else None,
            webhook_event_id=event.id if event else None,
            payload={
                "routing_decision": state.get("routing_decision"),
                "score_label": (state.get("score_result") or {}).get("score_label"),
                "api_call_count": state.get("api_call_count"),
            },
        )
        db.commit()
        return {"result": result, "workflow_path": result["workflow_path"]}
    finally:
        db.close()


def build_crm_graph(provider: GeminiProvider | None = None):
    graph = StateGraph(CRMWorkflowState)

    graph.add_node("capture", capture_node)
    graph.add_node("normalise", normalise_node)
    graph.add_node("idempotency_check", idempotency_node)
    graph.add_node("identity_resolution", identity_resolution_node)
    graph.add_node("guardrails", guardrails_node)

    def _qual(state: CRMWorkflowState) -> dict[str, Any]:
        return qualification_node(state, provider=provider)

    graph.add_node("qualification", _qual)
    graph.add_node("deterministic_scoring", scoring_node)
    graph.add_node("routing_decision", routing_node)
    graph.add_node("audit", audit_node)

    graph.set_entry_point("capture")
    graph.add_edge("capture", "normalise")
    graph.add_edge("normalise", "idempotency_check")
    graph.add_conditional_edges(
        "idempotency_check",
        route_after_idempotency,
        {"identity_resolution": "identity_resolution", "audit": "audit"},
    )
    graph.add_edge("identity_resolution", "guardrails")
    graph.add_conditional_edges(
        "guardrails",
        route_after_guardrails,
        {"qualification": "qualification", "scoring": "deterministic_scoring"},
    )
    graph.add_edge("qualification", "deterministic_scoring")
    graph.add_edge("deterministic_scoring", "routing_decision")
    graph.add_edge("routing_decision", "audit")
    graph.add_edge("audit", END)
    return graph.compile()


def run_crm_workflow(
    *,
    source: str,
    payload: dict[str, Any],
    qualify: bool = True,
    subsequent_reply: str | None = None,
    previous_extraction: QualificationExtraction | None = None,
    provider: GeminiProvider | None = None,
) -> dict[str, Any]:
    workflow = build_crm_graph(provider=provider)
    initial: CRMWorkflowState = {
        "raw_payload": payload,
        "source": source,
        "qualify": qualify,
        "subsequent_reply": subsequent_reply,
        "previous_extraction": previous_extraction,
        "api_call_count": 0,
        "workflow_path": [],
    }
    logger.info("CRM workflow start source=%s payload=%s", source, mask_mapping(payload))
    final_state = workflow.invoke(initial)
    return final_state.get("result") or {
        "error": final_state.get("error") or "workflow_produced_no_result",
        "workflow_path": final_state.get("workflow_path"),
    }
