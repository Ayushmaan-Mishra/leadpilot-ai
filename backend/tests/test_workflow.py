"""LangGraph workflow path tests with mocked Gemini provider."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agents.workflow import run_qualification
from app.core.config import Settings
from app.schemas.qualification import (
    BudgetAvailability,
    DecisionAuthority,
    PurchaseIntent,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
    WorkflowOutcome,
)
from app.services.gemini_provider import GeminiProvider, StructuredGenerationResult


def _provider_returning(extraction: QualificationExtraction) -> GeminiProvider:
    client = MagicMock()
    # Bypass real generate by stubbing provider.generate_structured via subclass
    settings = Settings(
        gemini_api_key="test",
        gemini_model="gemini-3.5-flash-lite",
        llm_max_retries=0,
        llm_max_repair_attempts=0,
    )
    provider = GeminiProvider(settings=settings, client=client)

    def _gen(**kwargs):
        return StructuredGenerationResult(
            parsed=extraction,
            raw_text=extraction.model_dump_json(),
            model_name="gemini-3.5-flash-lite",
            prompt_version="qualification_v1",
            latency_ms=12.0,
            token_usage={"prompt_tokens": 1, "candidates_tokens": 1, "total_tokens": 2},
            api_call_count=1,
        )

    provider.generate_structured = _gen  # type: ignore[method-assign]
    return provider


def test_opt_out_short_circuits_without_llm():
    provider = _provider_returning(
        QualificationExtraction(
            extraction_confidence=0.1,
            budget_availability=BudgetAvailability.UNKNOWN,
            purchase_intent=PurchaseIntent.UNKNOWN,
            urgency=PurchaseUrgency.UNKNOWN,
            decision_authority=DecisionAuthority.UNKNOWN,
            service_fit=ServiceFit.UNKNOWN,
        )
    )
    # If LLM were called this would still work, but path should skip AI
    calls = {"n": 0}
    original = provider.generate_structured

    def wrapped(**kwargs):
        calls["n"] += 1
        return original(**kwargs)

    provider.generate_structured = wrapped  # type: ignore[method-assign]

    result = run_qualification(
        source="instagram",
        payload={
            "event_id": "ig-opt",
            "event_type": "dm",
            "sender_id": "x",
            "username": "u",
            "text": "Please unsubscribe and stop messaging me. I opt out.",
        },
        provider=provider,
    )
    assert result.outcome == WorkflowOutcome.OPTED_OUT
    assert calls["n"] == 0
    assert result.clarifying_questions == []
    assert "initial_guardrails" in result.workflow_path
    assert "ai_qualification" not in result.workflow_path


def test_sensitive_case_human_review():
    provider = _provider_returning(
        QualificationExtraction(
            extraction_confidence=0.1,
            budget_availability=BudgetAvailability.UNKNOWN,
            purchase_intent=PurchaseIntent.UNKNOWN,
            urgency=PurchaseUrgency.UNKNOWN,
            decision_authority=DecisionAuthority.UNKNOWN,
            service_fit=ServiceFit.UNKNOWN,
        )
    )
    result = run_qualification(
        source="website",
        payload={
            "submission_id": "s1",
            "email": "a@example.com",
            "message": "This is a complaint. I want to speak to a human manager about legal action.",
        },
        provider=provider,
    )
    assert result.outcome == WorkflowOutcome.SENSITIVE_HUMAN_REVIEW
    assert result.clarifying_questions == []


def test_needs_clarification_for_missing_budget():
    extraction = QualificationExtraction(
        customer_name="Rahul",
        email="rahul@vermatech.io",
        company="Verma Tech",
        business_requirement="custom web app",
        requested_service="web app",
        budget_amount=None,
        budget_availability=BudgetAvailability.UNKNOWN,
        purchase_timeline="next quarter",
        urgency=PurchaseUrgency.MEDIUM_TERM,
        decision_authority=DecisionAuthority.UNKNOWN,
        service_fit=ServiceFit.PARTIAL,
        purchase_intent=PurchaseIntent.MEDIUM,
        missing_critical_information=["budget", "authority"],
        evidence=[{"field": "business_requirement", "quote": "custom web app", "rationale": "stated"}],
        extraction_confidence=0.6,
        language_detected="en",
    )
    provider = _provider_returning(extraction)
    result = run_qualification(
        source="website",
        payload={
            "submission_id": "web-warm-002",
            "name": "Rahul Verma",
            "email": "rahul@vermatech.io",
            "company": "Verma Tech",
            "message": "Interested in a custom web app for our operations team. Timeline is flexible, maybe next quarter. Not sure about budget yet.",
        },
        provider=provider,
    )
    assert result.outcome == WorkflowOutcome.NEEDS_CLARIFICATION
    assert 1 <= len(result.clarifying_questions) <= 2


def test_llm_failure_path():
    settings = Settings(gemini_api_key="test", gemini_model="gemini-3.5-flash-lite", llm_max_retries=0)
    provider = GeminiProvider(settings=settings, client=MagicMock())

    def boom(**kwargs):
        from app.services.gemini_provider import GeminiProviderError

        raise GeminiProviderError("simulated timeout", retryable=False)

    provider.generate_structured = boom  # type: ignore[method-assign]
    result = run_qualification(
        source="website",
        payload={
            "submission_id": "x",
            "email": "a@example.com",
            "message": "Need CRM automation for our sales team next month.",
        },
        provider=provider,
    )
    assert result.outcome == WorkflowOutcome.LLM_FAILURE
    assert result.extraction is None
    assert result.failure_reason
