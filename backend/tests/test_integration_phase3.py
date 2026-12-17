"""Limited real Gemini Phase 3 integration — qualification + persistence + scoring.

Run: pytest -m integration -s tests/test_integration_phase3.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core import database as db_module
from app.core.config import get_settings
from app.main import app
from app.models.crm import Lead, ScoreHistory
from app.services.gemini_provider import reset_gemini_provider
from sqlalchemy import select

pytestmark = pytest.mark.integration

client = TestClient(app)


@pytest.fixture(autouse=True)
def _require_key():
    settings = get_settings()
    if not (settings.gemini_api_key and settings.gemini_model):
        pytest.skip("GEMINI_API_KEY / GEMINI_MODEL not configured")
    reset_gemini_provider()
    yield
    reset_gemini_provider()


def test_real_gemini_persist_and_score():
    payload = {
        "submission_id": "phase3-real-hot-001",
        "name": "Ananya Mehta",
        "email": "ananya.mehta@brightretail.in",
        "phone": "+91 98765 43210",
        "company": "Bright Retail Pvt Ltd",
        "location": "Bengaluru",
        "message": (
            "We need a CRM automation system to capture Instagram and website leads. "
            "I am the founder and decision maker. Budget is about INR 3,00,000. "
            "We want to start within two weeks."
        ),
        "submitted_at": "2026-03-10T10:00:00Z",
    }
    response = client.post("/api/webhooks/website", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["lead_id"]
    assert body["api_call_count"] >= 1
    assert body.get("idempotent_replay") is False
    assert body["score"]["score_label"] in {"Hot", "Warm", "Cold", "Unavailable"}
    # Prefer Hot for this clear case, but do not fabricate — record actual
    print(
        "PHASE3_REAL",
        {
            "lead_id": body["lead_id"],
            "score": body["score"],
            "model": body.get("model_name"),
            "prompt": body.get("prompt_version"),
            "latency_ms": body.get("latency_ms"),
            "tokens": body.get("token_usage"),
            "api_call_count": body.get("api_call_count"),
            "routing": body.get("routing_decision"),
        },
    )
    db = db_module.SessionLocal()
    try:
        lead = db.get(Lead, body["lead_id"])
        assert lead is not None
        assert lead.extracted_fields_json is not None or lead.scoring_unavailable
        scores = db.scalars(select(ScoreHistory).where(ScoreHistory.lead_id == lead.id)).all()
        assert len(scores) >= 1
    finally:
        db.close()

    # Idempotent replay must not call Gemini again
    replay = client.post("/api/webhooks/website", json=payload).json()
    assert replay["idempotent_replay"] is True
    assert replay["api_call_count"] == 0
