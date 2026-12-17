"""Phase 5 dashboard API — stats, public settings, conversations."""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.schemas.qualification import QualificationExtraction
from app.services.gemini_provider import GeminiProvider, StructuredGenerationResult

client = TestClient(app)

_STATS_KEYS = {
    "leads_total",
    "by_status",
    "by_score_label",
    "open_reviews",
    "open_errors",
    "hot_leads",
    "warm_leads",
    "cold_leads",
    "meetings_booked",
    "messages_delivered",
    "actions_completed",
    "actions_failed",
    "actions_pending",
    "actions_suppressed",
    "by_source",
    "activity_by_day",
    "funnel",
    "action_outcomes",
    "recent_leads",
    "recent_activities",
}

_SETTINGS_PUBLIC_KEYS = {
    "llm_provider",
    "gemini_model",
    "demo_mode",
    "qualification_prompt_version",
    "scoring_version",
    "hot_threshold",
    "warm_threshold",
    "automation_confidence_threshold",
    "max_outreach_per_24h",
    "max_warm_followups_per_24h",
    "max_transactional_replies_per_24h",
    "max_clarifying_questions",
    "clarification_expiry_hours",
    "consultation_duration_minutes",
    "business_timezone",
    "simulated_messaging",
    "simulated_calendar",
    "phase",
    "app_version",
}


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


def test_crm_stats_expanded_keys(monkeypatch, synthetic_cases, sample_extraction):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider(sample_extraction))
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")

    created = client.post("/api/webhooks/website", json=case["payload"]).json()
    assert created.get("lead_id")

    stats = client.get("/api/crm/stats").json()
    assert _STATS_KEYS.issubset(stats.keys())
    assert stats["leads_total"] >= 1
    assert isinstance(stats["activity_by_day"], list)
    assert len(stats["activity_by_day"]) == 14
    assert all("date" in row and "count" in row for row in stats["activity_by_day"])
    assert isinstance(stats["funnel"], dict)
    assert "NEW" in stats["funnel"] or stats["leads_total"] >= 1
    assert isinstance(stats["recent_leads"], list)
    assert isinstance(stats["recent_activities"], list)


def test_settings_public_no_secrets():
    body = client.get("/api/settings/public").json()
    assert _SETTINGS_PUBLIC_KEYS.issubset(body.keys())
    assert body["phase"] == 5
    assert body["scoring_version"] == "scoring_v1"
    assert body["simulated_messaging"] is True
    assert body["simulated_calendar"] is True
    assert "gemini_api_key" not in body
    blob = str(body).lower()
    assert "api_key" not in blob


def test_conversations_list(monkeypatch, synthetic_cases, sample_extraction):
    from app.agents import crm_workflow

    monkeypatch.setattr(crm_workflow, "get_gemini_provider", lambda: _provider(sample_extraction))
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")

    lead_id = client.post("/api/webhooks/website", json=case["payload"]).json()["lead_id"]

    conv = client.get("/api/conversations", params={"limit": 20, "offset": 0}).json()
    assert "items" in conv
    assert conv["limit"] == 20
    assert conv["offset"] == 0
    ids = {row["lead_id"] for row in conv["items"]}
    assert lead_id in ids
    row = next(r for r in conv["items"] if r["lead_id"] == lead_id)
    assert row["message_count"] >= 1
    assert row["last_message_preview"]
    assert row["last_message_at"]
    for key in (
        "customer_name",
        "company",
        "score_label",
        "status",
        "primary_source",
        "opted_out",
    ):
        assert key in row