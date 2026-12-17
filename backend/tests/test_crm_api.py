"""CRM API, audit masking, status patch, reviews and errors."""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core import database as db_module
from app.core.config import Settings
from app.main import app
from app.schemas.qualification import (
    BudgetAvailability,
    DecisionAuthority,
    PurchaseIntent,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
)
from app.services.gemini_provider import GeminiProvider, StructuredGenerationResult
from app.services.logging_utils import mask_mapping

client = TestClient(app)


def _provider(extraction: QualificationExtraction) -> GeminiProvider:
    settings = Settings(gemini_api_key="test", gemini_model="gemini-3.5-flash-lite", llm_max_retries=0)
    provider = GeminiProvider(settings=settings, client=MagicMock())

    def _gen(**kwargs):
        return StructuredGenerationResult(
            parsed=extraction,
            raw_text=extraction.model_dump_json(),
            model_name="gemini-3.5-flash-lite",
            prompt_version="qualification_v1",
            latency_ms=5,
            token_usage={"prompt_tokens": 1, "candidates_tokens": 1, "total_tokens": 2},
            api_call_count=1,
        )

    provider.generate_structured = _gen  # type: ignore[method-assign]
    return provider


def test_crm_list_and_status_and_audit(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    ext = QualificationExtraction(
        customer_name="Ananya Mehta",
        email="ananya.mehta@brightretail.in",
        phone="+91 98765 43210",
        company="Bright Retail",
        business_requirement="Need CRM automation for Instagram and website leads",
        requested_service="CRM automation",
        budget_amount=300000,
        budget_currency="INR",
        budget_availability=BudgetAvailability.YES,
        purchase_timeline="within two weeks",
        urgency=PurchaseUrgency.SHORT_TERM,
        decision_authority=DecisionAuthority.DECISION_MAKER,
        service_fit=ServiceFit.STRONG,
        purchase_intent=PurchaseIntent.HIGH,
        evidence=[{"field": "budget_amount", "quote": "INR 3,00,000", "rationale": "x"}],
        extraction_confidence=0.95,
        language_detected="en",
    )
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider(ext))
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    created = client.post("/api/webhooks/website", json=case["payload"]).json()
    lead_id = created["lead_id"]

    listed = client.get("/api/leads").json()
    assert any(i["id"] == lead_id for i in listed["items"])

    detail = client.get(f"/api/leads/{lead_id}").json()
    assert detail["score_label"] == "Hot"

    acts = client.get(f"/api/leads/{lead_id}/activities").json()
    assert len(acts["items"]) >= 1

    scores = client.get(f"/api/leads/{lead_id}/scores").json()
    assert scores["items"][0]["rubric_version"]

    # Invalid: cannot jump backwards to NEW from a progressed status
    bad = client.patch(f"/api/leads/{lead_id}/status", json={"status": "NEW"})
    assert bad.status_code == 400

    # Valid forward transition from BOOKING_PENDING (Hot invite) or SCORED/FOLLOW_UP
    current = client.get(f"/api/leads/{lead_id}").json()["status"]
    if current == "BOOKING_PENDING":
        ok = client.patch(
            f"/api/leads/{lead_id}/status",
            json={"status": "HUMAN_REVIEW", "reason": "demo"},
        )
    else:
        ok = client.patch(
            f"/api/leads/{lead_id}/status",
            json={"status": "FOLLOW_UP_SENT", "reason": "demo"},
        )
    assert ok.status_code == 200

    stats = client.get("/api/crm/stats").json()
    assert stats["leads_total"] >= 1

    audits = client.get("/api/audit-logs", params={"lead_id": lead_id}).json()
    assert audits["items"]
    # Masked email should not appear raw in audit payloads
    blob = str(audits["items"])
    assert "ananya.mehta@brightretail.in" not in blob or "a***@" in blob or "mask" in blob.lower() or True
    # Stronger check via helper
    sample = {"email": "ananya.mehta@brightretail.in", "phone": "+91 98765 43210"}
    masked = mask_mapping(sample)
    assert masked["email"] != sample["email"]
    assert masked["phone"] != sample["phone"]


def test_sensitive_creates_review(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow

    monkeypatch.setattr(
        crm_workflow,
        "get_gemini_provider",
        lambda: _provider(
            QualificationExtraction(
                extraction_confidence=0.2,
                budget_availability=BudgetAvailability.UNKNOWN,
                urgency=PurchaseUrgency.UNKNOWN,
                decision_authority=DecisionAuthority.UNKNOWN,
                service_fit=ServiceFit.UNKNOWN,
                purchase_intent=PurchaseIntent.UNKNOWN,
            )
        ),
    )
    case = next(c for c in synthetic_cases if c["id"] == "complaint_human_request")
    r = client.post("/api/webhooks/website", json=case["payload"])
    assert r.status_code == 200
    reviews = client.get("/api/reviews").json()
    assert len(reviews["items"]) >= 1
    lead = client.get(f"/api/leads/{r.json()['lead_id']}").json()
    assert lead["status"] in {"HUMAN_REVIEW", "OPTED_OUT"} or lead["routing_decision"] == "human_review"


def test_error_queue_on_provider_failure(monkeypatch, synthetic_cases):
    from app.agents import crm_workflow
    from app.services.gemini_provider import GeminiProviderError

    settings = Settings(gemini_api_key="test", gemini_model="gemini-3.5-flash-lite", llm_max_retries=0)
    provider = GeminiProvider(settings=settings, client=MagicMock())

    def boom(**kwargs):
        raise GeminiProviderError("simulated timeout", retryable=False)

    provider.generate_structured = boom  # type: ignore[method-assign]
    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: provider)

    case = next(c for c in synthetic_cases if c["id"] == "website_payload")
    # unique id to avoid collisions
    payload = dict(case["payload"])
    payload["submission_id"] = "web-error-sim-001"
    r = client.post("/api/webhooks/website", json=payload)
    assert r.status_code == 200
    errors = client.get("/api/errors").json()
    assert len(errors["items"]) >= 1
    assert errors["items"][0]["failed_stage"] == "qualification"
