"""Limited real Gemini integration tests — preserve free-tier quota.

Run explicitly:
  pytest -m integration -s
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import get_settings
from app.main import app
from app.schemas.qualification import WorkflowOutcome
from app.services.gemini_provider import GeminiProvider, reset_gemini_provider

pytestmark = pytest.mark.integration

client = TestClient(app)


class Ping(BaseModel):
    ok: bool
    note: str


def _has_real_key() -> bool:
    settings = get_settings()
    return bool(settings.gemini_api_key and settings.gemini_model)


@pytest.fixture(autouse=True)
def _require_key():
    if not _has_real_key():
        pytest.skip("GEMINI_API_KEY / GEMINI_MODEL not configured")
    reset_gemini_provider()
    yield
    reset_gemini_provider()


def test_real_minimal_structured_output():
    provider = GeminiProvider()
    result = provider.generate_structured(
        prompt="Return JSON with ok=true and note=phase2-connected.",
        response_model=Ping,
        prompt_version="connectivity_ping",
    )
    assert result.parsed.ok is True
    assert result.api_call_count >= 1
    assert result.latency_ms > 0
    print(
        "REAL_PING",
        {
            "model": result.model_name,
            "latency_ms": result.latency_ms,
            "tokens": result.token_usage,
            "calls": result.api_call_count,
        },
    )


def test_real_hot_lead_qualification(synthetic_cases):
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    response = client.post("/api/webhooks/website", json=case["payload"])
    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] in {
        WorkflowOutcome.QUALIFIED.value,
        WorkflowOutcome.NEEDS_CLARIFICATION.value,
    }
    assert body["extraction"] is not None
    assert body["model_name"]
    assert body["api_call_count"] >= 1
    assert body["outcome"] not in {
        WorkflowOutcome.LLM_FAILURE.value,
        WorkflowOutcome.SCHEMA_VALIDATION_FAILURE.value,
    }
    print(
        "REAL_QUALIFICATION",
        {
            "outcome": body["outcome"],
            "model": body["model_name"],
            "prompt_version": body["prompt_version"],
            "latency_ms": body["latency_ms"],
            "token_usage": body["token_usage"],
            "api_call_count": body["api_call_count"],
            "confidence": body["extraction"]["extraction_confidence"],
            "service": body["extraction"].get("requested_service"),
            "budget": body["extraction"].get("budget_amount"),
            "extraction": body["extraction"],
        },
    )
