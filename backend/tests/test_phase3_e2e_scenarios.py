"""End-to-end Phase 3 scenarios A–G with mocked Gemini (deterministic)."""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core import database as db_module
from app.core.config import Settings
from app.main import app
from app.models.crm import Lead, Message, WebhookEvent
from app.schemas.qualification import (
    BudgetAvailability,
    DecisionAuthority,
    PurchaseIntent,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
)
from app.services.gemini_provider import GeminiProvider, StructuredGenerationResult
from sqlalchemy import func, select

client = TestClient(app)


def _provider_for(extraction: QualificationExtraction) -> GeminiProvider:
    settings = Settings(gemini_api_key="test", gemini_model="gemini-3.5-flash-lite", llm_max_retries=0)
    provider = GeminiProvider(settings=settings, client=MagicMock())
    provider._n = 0  # type: ignore[attr-defined]

    def _gen(**kwargs):
        provider._n += 1  # type: ignore[attr-defined]
        return StructuredGenerationResult(
            parsed=extraction,
            raw_text=extraction.model_dump_json(),
            model_name="gemini-3.5-flash-lite",
            prompt_version="qualification_v1",
            latency_ms=8,
            token_usage={"prompt_tokens": 2, "candidates_tokens": 2, "total_tokens": 4},
            api_call_count=1,
        )

    provider.generate_structured = _gen  # type: ignore[method-assign]
    return provider


HOT = QualificationExtraction(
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
    evidence=[
        {"field": "budget_amount", "quote": "Budget is about INR 3,00,000", "rationale": "budget"},
        {"field": "business_requirement", "quote": "CRM automation system", "rationale": "need"},
    ],
    extraction_confidence=0.95,
    language_detected="en",
)

WARM = QualificationExtraction(
    customer_name="Rahul Verma",
    email="rahul@vermatech.io",
    company="Verma Tech",
    business_requirement="custom web app for operations team",
    requested_service="web app",
    budget_availability=BudgetAvailability.UNKNOWN,
    purchase_timeline="next quarter",
    urgency=PurchaseUrgency.MEDIUM_TERM,
    decision_authority=DecisionAuthority.UNKNOWN,
    service_fit=ServiceFit.PARTIAL,
    purchase_intent=PurchaseIntent.MEDIUM,
    missing_critical_information=["budget", "authority"],
    evidence=[{"field": "business_requirement", "quote": "custom web app", "rationale": "x"}],
    extraction_confidence=0.72,
    language_detected="en",
)


def test_scenario_a_hot_website(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider_for(HOT))
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    payload = dict(case["payload"])
    payload["submission_id"] = "scenario-a-hot"
    r = client.post("/api/webhooks/website", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["score"]["score_label"] == "Hot"
    assert body["lead_id"]
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, body["lead_id"])
        assert lead is not None
        assert lead.numerical_score is not None and lead.numerical_score >= 75
        assert lead.extracted_fields_json is not None
    finally:
        db.close()


def test_scenario_b_cross_channel_dedupe(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider_for(HOT))
    web = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    web_payload = dict(web["payload"])
    web_payload["submission_id"] = "scenario-b-web"
    r1 = client.post("/api/webhooks/website", json=web_payload).json()
    lead_id = r1["lead_id"]

    ig_payload = {
        "event_id": "scenario-b-ig",
        "event_type": "dm",
        "sender_id": "ig_shared_user",
        "username": "ananya.ops",
        "text": "Following up from Instagram — same project, email ananya.mehta@brightretail.in",
        "timestamp": "2026-03-11T10:00:00Z",
        "thread_messages": [],
    }
    # Extraction should include same email for identity link; mock returns HOT with email
    r2 = client.post("/api/webhooks/instagram", json=ig_payload).json()
    assert r2["lead_id"] == lead_id
    assert "instagram" in r2["lead"]["sources"]
    assert "website" in r2["lead"]["sources"]
    db = db_module.SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(Lead)) == 1
        msgs = db.scalars(select(Message).where(Message.lead_id == lead_id)).all()
        assert len(msgs) >= 2
    finally:
        db.close()


def test_scenario_c_idempotent_replay(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    provider = _provider_for(HOT)
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: provider)
    payload = {
        "submission_id": "scenario-c",
        "name": "Ananya Mehta",
        "email": "ananya.mehta@brightretail.in",
        "phone": "+91 98765 43210",
        "company": "Bright Retail Pvt Ltd",
        "location": "Bengaluru",
        "message": "We need a CRM automation system. I am the founder. Budget INR 300000. Start in two weeks.",
        "submitted_at": "2026-03-10T10:00:00Z",
    }
    assert client.post("/api/webhooks/website", json=payload).status_code == 200
    n1 = provider._n  # type: ignore[attr-defined]
    r2 = client.post("/api/webhooks/website", json=payload).json()
    assert r2["idempotent_replay"] is True
    assert provider._n == n1  # type: ignore[attr-defined]
    db = db_module.SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        assert db.scalar(select(func.count()).select_from(Lead)) == 1
    finally:
        db.close()


def test_scenario_d_warm_clarification(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider_for(WARM))
    case = next(c for c in synthetic_cases if c["id"] == "warm_missing_budget")
    payload = dict(case["payload"])
    payload["submission_id"] = "scenario-d-warm"
    r = client.post("/api/webhooks/website", json=payload).json()
    assert r["qualification_outcome"] == "needs_clarification" or r["score"]["routing_decision"] in {
        "ask_clarification",
        "send_follow_up",
        "human_review",
    }
    assert len(r["clarifying_questions"]) <= 2
    if r["qualification_outcome"] == "needs_clarification":
        assert len(r["clarifying_questions"]) >= 1


def test_scenario_e_sensitive_review(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider_for(WARM))
    case = next(c for c in synthetic_cases if c["id"] == "complaint_human_request")
    payload = dict(case["payload"])
    payload["submission_id"] = "scenario-e-sens"
    r = client.post("/api/webhooks/website", json=payload).json()
    reviews = client.get("/api/reviews").json()["items"]
    assert any(x["lead_id"] == r["lead_id"] for x in reviews)


def test_scenario_f_opt_out(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider_for(HOT))
    case = next(c for c in synthetic_cases if c["id"] == "opt_out_request")
    payload = dict(case["payload"])
    payload["event_id"] = "scenario-f-opt"
    r = client.post("/api/webhooks/instagram", json=payload).json()
    lead = client.get(f"/api/leads/{r['lead_id']}").json()
    assert lead["opted_out"] is True
    assert lead["status"] == "OPTED_OUT"
    # repeat
    r2 = client.post("/api/webhooks/instagram", json=payload).json()
    assert r2["idempotent_replay"] is True
    lead2 = client.get(f"/api/leads/{r['lead_id']}").json()
    assert lead2["opted_out"] is True


def test_scenario_g_error_record(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow
    from app.services.gemini_provider import GeminiTimeoutError

    settings = Settings(gemini_api_key="test", gemini_model="gemini-3.5-flash-lite", llm_max_retries=0)
    provider = GeminiProvider(settings=settings, client=MagicMock())
    provider.generate_structured = lambda **kwargs: (_ for _ in ()).throw(  # type: ignore
        GeminiTimeoutError("simulated timeout")
    )
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: provider)
    payload = {
        "submission_id": "scenario-g-err",
        "email": "ops@example.com",
        "message": "Need CRM automation for our sales desk next month.",
        "submitted_at": "2026-03-10T10:00:00Z",
    }
    r = client.post("/api/webhooks/website", json=payload)
    assert r.status_code == 200
    errors = client.get("/api/errors").json()["items"]
    assert any(e["failed_stage"] == "qualification" for e in errors)
    # Lead still persisted
    assert r.json()["lead_id"] is not None
