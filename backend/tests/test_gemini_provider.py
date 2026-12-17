"""Unit tests for Gemini provider — mocked responses only."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.services.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    GeminiRateLimitError,
    GeminiSchemaError,
)


class TinyOut(BaseModel):
    ok: bool
    note: str = Field(default="x")


def _settings(**overrides) -> Settings:
    data = {
        "gemini_api_key": "test-key",
        "gemini_model": "gemini-3.5-flash-lite",
        "llm_timeout_seconds": 5,
        "llm_max_retries": 2,
        "llm_max_repair_attempts": 1,
        "llm_request_limit_per_minute": 20,
    }
    data.update(overrides)
    return Settings(**data)


def test_structured_success_tracks_usage():
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(
        text='{"ok": true, "note": "hi"}',
        usage_metadata=SimpleNamespace(
            prompt_token_count=10,
            candidates_token_count=5,
            total_token_count=15,
        ),
    )
    provider = GeminiProvider(settings=_settings(), client=client)
    result = provider.generate_structured(
        prompt="ping",
        response_model=TinyOut,
        prompt_version="qualification_v1",
    )
    assert result.parsed.ok is True
    assert result.api_call_count == 1
    assert result.token_usage["total_tokens"] == 15
    assert provider.stats.api_call_count == 1
    assert provider.stats.last_prompt_version == "qualification_v1"


def test_malformed_output_repair_then_success():
    client = MagicMock()
    client.models.generate_content.side_effect = [
        SimpleNamespace(
            text='{"ok": "not-a-bool"}',
            usage_metadata=SimpleNamespace(
                prompt_token_count=1, candidates_token_count=1, total_token_count=2
            ),
        ),
        SimpleNamespace(
            text='{"ok": true, "note": "fixed"}',
            usage_metadata=SimpleNamespace(
                prompt_token_count=2, candidates_token_count=2, total_token_count=4
            ),
        ),
    ]
    provider = GeminiProvider(settings=_settings(llm_max_repair_attempts=2), client=client)
    result = provider.generate_structured(prompt="ping", response_model=TinyOut)
    assert result.parsed.ok is True
    assert result.repair_attempts == 1
    assert result.api_call_count == 2


def test_malformed_output_exhausts_repairs():
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(
        text='{"ok": "nope"}',
        usage_metadata=None,
    )
    provider = GeminiProvider(settings=_settings(llm_max_repair_attempts=1), client=client)
    with pytest.raises(GeminiSchemaError):
        provider.generate_structured(prompt="ping", response_model=TinyOut)


def test_rate_limit_not_continuously_retried():
    client = MagicMock()

    class FakeRateLimit(Exception):
        code = 429

    client.models.generate_content.side_effect = FakeRateLimit("RESOURCE_EXHAUSTED rate limit")
    provider = GeminiProvider(settings=_settings(llm_max_retries=5), client=client)
    with pytest.raises(GeminiRateLimitError):
        provider.generate_structured(prompt="ping", response_model=TinyOut)
    assert client.models.generate_content.call_count == 1


def test_local_request_limit():
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(
        text='{"ok": true, "note": "x"}',
        usage_metadata=None,
    )
    provider = GeminiProvider(
        settings=_settings(llm_request_limit_per_minute=1),
        client=client,
    )
    provider.generate_structured(prompt="one", response_model=TinyOut)
    with pytest.raises(GeminiRateLimitError):
        provider.generate_structured(prompt="two", response_model=TinyOut)


def test_timeout_classified_and_retried():
    client = MagicMock()

    class FakeTimeout(Exception):
        code = 504

    client.models.generate_content.side_effect = [
        FakeTimeout("timed out"),
        SimpleNamespace(text='{"ok": true, "note": "ok"}', usage_metadata=None),
    ]
    provider = GeminiProvider(
        settings=_settings(llm_max_retries=2),
        client=client,
    )
    # Patch sleep to keep tests fast
    provider._sleep_backoff = lambda attempt: None  # type: ignore[method-assign]
    result = provider.generate_structured(prompt="ping", response_model=TinyOut)
    assert result.parsed.ok is True
    assert client.models.generate_content.call_count == 2


def test_never_mocks_failed_calls():
    client = MagicMock()
    client.models.generate_content.side_effect = RuntimeError("upstream down")
    provider = GeminiProvider(settings=_settings(llm_max_retries=0), client=client)
    with pytest.raises(GeminiProviderError):
        provider.generate_structured(prompt="ping", response_model=TinyOut)
