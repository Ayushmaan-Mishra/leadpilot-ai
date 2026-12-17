"""Webhook idempotency and CRM persistence tests with mocked Gemini."""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core import database as db_module
from app.main import app
from app.models.crm import Lead, QualificationRecord, WebhookEvent
from app.schemas.qualification import (
    BudgetAvailability,
    DecisionAuthority,
    PurchaseIntent,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
)
from app.services.gemini_provider import GeminiProvider, StructuredGenerationResult
from app.core.config import Settings
from sqlalchemy import func, select

client = TestClient(app)


def _hot_extraction() -> QualificationExtraction:
    return QualificationExtraction(
        customer_name="Ananya Mehta",
        email="ananya.mehta@brightretail.in",
        phone="+91 98765 43210",
        company="Bright Retail Pvt Ltd",
        location="Bengaluru",
        business_requirement="CRM automation system to capture Instagram and website leads",
        requested_service="CRM automation",
        budget_amount=300000,
        budget_currency="INR",
        budget_availability=BudgetAvailability.YES,
        purchase_timeline="within two weeks",
        urgency=PurchaseUrgency.SHORT_TERM,
        decision_authority=DecisionAuthority.DECISION_MAKER,
        service_fit=ServiceFit.STRONG,
        purchase_intent=PurchaseIntent.HIGH,
        missing_critical_information=[],
        evidence=[
            {"field": "budget_amount", "quote": "Budget is about INR 3,00,000", "rationale": "budget"},
            {"field": "decision_authority", "quote": "founder and decision maker", "rationale": "authority"},
        ],
        extraction_confidence=0.95,
        language_detected="en",
    )


def _mock_provider(extraction: QualificationExtraction) -> GeminiProvider:
    settings = Settings(gemini_api_key="test", gemini_model="gemini-3.5-flash-lite", llm_max_retries=0)
    provider = GeminiProvider(settings=settings, client=MagicMock())
    calls = {"n": 0}

    def _gen(**kwargs):
        calls["n"] += 1
        return StructuredGenerationResult(
            parsed=extraction,
            raw_text=extraction.model_dump_json(),
            model_name="gemini-3.5-flash-lite",
            prompt_version="qualification_v1",
            latency_ms=10.0,
            token_usage={"prompt_tokens": 1, "candidates_tokens": 1, "total_tokens": 2},
            api_call_count=1,
        )

    provider.generate_structured = _gen  # type: ignore[method-assign]
    provider._calls = calls  # type: ignore[attr-defined]
    return provider


def test_repeated_webhook_no_duplicate_gemini(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    provider = _mock_provider(_hot_extraction())
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: provider)

    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    r1 = client.post("/api/webhooks/website", json=case["payload"])
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["idempotent_replay"] is False
    assert body1["api_call_count"] >= 1
    lead_id = body1["lead_id"]

    r2 = client.post("/api/webhooks/website", json=case["payload"])
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["idempotent_replay"] is True
    assert body2["api_call_count"] == 0
    assert body2["lead_id"] == lead_id

    db = db_module.SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(Lead)) == 1
        assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        # Only one successful qualification from first call
        assert db.scalar(select(func.count()).select_from(QualificationRecord)) == 1
        assert provider._calls["n"] == 1
    finally:
        db.close()


def test_conflicting_payload_same_event_id(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    provider = _mock_provider(_hot_extraction())
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: provider)
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    assert client.post("/api/webhooks/website", json=case["payload"]).status_code == 200
    conflict = dict(case["payload"])
    conflict["message"] = "Completely different payload content"
    r = client.post("/api/webhooks/website", json=conflict)
    assert r.status_code == 409


def test_opt_out_persists_on_repeat(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    provider = _mock_provider(_hot_extraction())
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: provider)
    case = next(c for c in synthetic_cases if c["id"] == "opt_out_request")
    r1 = client.post("/api/webhooks/instagram", json=case["payload"])
    assert r1.status_code == 200
    lead_id = r1.json()["lead_id"]
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, lead_id)
        assert lead is not None
        assert lead.opted_out is True
        assert lead.status == "OPTED_OUT"
    finally:
        db.close()

    r2 = client.post("/api/webhooks/instagram", json=case["payload"])
    assert r2.status_code == 200
    assert r2.json()["idempotent_replay"] is True
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, lead_id)
        assert lead.opted_out is True
        assert lead.status == "OPTED_OUT"
    finally:
        db.close()
