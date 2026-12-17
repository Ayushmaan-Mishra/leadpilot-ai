"""Reusable Gemini provider with structured output, retries, and usage tracking."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, TypeVar

from google import genai
from google.genai import types
from google.genai.errors import APIError, ClientError, ServerError
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.services.logging_utils import mask_text

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class GeminiProviderError(Exception):
    """Base provider error — never silently replaced with mocked LLM output."""

    def __init__(self, message: str, *, retryable: bool = False, status_code: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class GeminiRateLimitError(GeminiProviderError):
    def __init__(self, message: str, status_code: int | None = 429):
        super().__init__(message, retryable=False, status_code=status_code)


class GeminiTimeoutError(GeminiProviderError):
    def __init__(self, message: str):
        super().__init__(message, retryable=True, status_code=None)


class GeminiSchemaError(GeminiProviderError):
    def __init__(self, message: str):
        super().__init__(message, retryable=True, status_code=None)


@dataclass
class GeminiUsageStats:
    api_call_count: int = 0
    total_latency_ms: float = 0.0
    prompt_tokens: int = 0
    candidates_tokens: int = 0
    total_tokens: int = 0
    last_model: str | None = None
    last_prompt_version: str | None = None

    def record(
        self,
        *,
        model: str,
        prompt_version: str | None,
        latency_ms: float,
        prompt_tokens: int | None,
        candidates_tokens: int | None,
        total_tokens: int | None,
    ) -> None:
        self.api_call_count += 1
        self.total_latency_ms += latency_ms
        self.last_model = model
        self.last_prompt_version = prompt_version
        if prompt_tokens:
            self.prompt_tokens += prompt_tokens
        if candidates_tokens:
            self.candidates_tokens += candidates_tokens
        if total_tokens:
            self.total_tokens += total_tokens

    def as_dict(self) -> dict[str, Any]:
        return {
            "api_call_count": self.api_call_count,
            "total_latency_ms": round(self.total_latency_ms, 2),
            "prompt_tokens": self.prompt_tokens,
            "candidates_tokens": self.candidates_tokens,
            "total_tokens": self.total_tokens,
            "last_model": self.last_model,
            "last_prompt_version": self.last_prompt_version,
        }


@dataclass
class StructuredGenerationResult:
    parsed: BaseModel
    raw_text: str
    model_name: str
    prompt_version: str | None
    latency_ms: float
    token_usage: dict[str, int | None]
    api_call_count: int
    repair_attempts: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


class GeminiProvider:
    """Thin wrapper around Google Gen AI SDK with free-tier-safe controls."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: Any | None = None,
        stats: GeminiUsageStats | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._stats = stats or GeminiUsageStats()
        self._lock = threading.Lock()
        self._request_timestamps: deque[float] = deque()
        self._client = client
        if self._client is None:
            if not self.settings.gemini_api_key:
                raise GeminiProviderError(
                    "GEMINI_API_KEY is not configured",
                    retryable=False,
                )
            timeout_ms = int(self.settings.llm_timeout_seconds * 1000)
            self._client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )

    @property
    def model_name(self) -> str:
        return self.settings.gemini_model

    @property
    def stats(self) -> GeminiUsageStats:
        return self._stats

    def _enforce_request_limit(self) -> None:
        limit = max(1, self.settings.llm_request_limit_per_minute)
        now = time.monotonic()
        with self._lock:
            while self._request_timestamps and now - self._request_timestamps[0] > 60:
                self._request_timestamps.popleft()
            if len(self._request_timestamps) >= limit:
                raise GeminiRateLimitError(
                    f"Local request limit exceeded ({limit}/minute). "
                    "Stopping to preserve free-tier quota."
                )
            self._request_timestamps.append(now)

    def _classify_api_error(self, exc: Exception) -> GeminiProviderError:
        status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        message = mask_text(str(exc))
        if status == 429 or "RESOURCE_EXHAUSTED" in message or "rate" in message.lower():
            return GeminiRateLimitError(message, status_code=429)
        if status in {408, 504} or "timeout" in message.lower() or "timed out" in message.lower():
            return GeminiTimeoutError(message)
        if isinstance(exc, ServerError) or (isinstance(status, int) and status >= 500):
            return GeminiProviderError(message, retryable=True, status_code=status)
        if isinstance(exc, ClientError) or (isinstance(status, int) and 400 <= status < 500):
            return GeminiProviderError(message, retryable=False, status_code=status)
        if isinstance(exc, APIError):
            return GeminiProviderError(message, retryable=False, status_code=status)
        return GeminiProviderError(message, retryable=False)

    def _sleep_backoff(self, attempt: int) -> None:
        # Exponential backoff with small jitter-less delay (deterministic tests)
        delay = min(8.0, (2**attempt) * 0.5)
        time.sleep(delay)

    def generate_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        system_instruction: str | None = None,
        prompt_version: str | None = None,
        temperature: float = 0.0,
        model: str | None = None,
        max_retries: int | None = None,
        max_repair_attempts: int | None = None,
    ) -> StructuredGenerationResult:
        """Call Gemini with structured JSON output and Pydantic validation.

        Rate-limit errors are not continuously retried.
        Failed real LLM calls are never replaced with mocked success payloads.
        """
        model_name = model or self.model_name
        retries = self.settings.llm_max_retries if max_retries is None else max_retries
        repairs = (
            self.settings.llm_max_repair_attempts
            if max_repair_attempts is None
            else max_repair_attempts
        )

        last_error: Exception | None = None
        repair_attempts = 0
        total_calls = 0
        total_latency = 0.0
        last_usage: dict[str, int | None] = {
            "prompt_tokens": None,
            "candidates_tokens": None,
            "total_tokens": None,
        }
        working_prompt = prompt

        for attempt in range(retries + 1):
            try:
                self._enforce_request_limit()
                config_kwargs: dict[str, Any] = {
                    "response_mime_type": "application/json",
                    "response_schema": response_model,
                    "temperature": temperature,
                }
                if system_instruction:
                    config_kwargs["system_instruction"] = system_instruction

                started = time.perf_counter()
                response = self._client.models.generate_content(
                    model=model_name,
                    contents=working_prompt,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                latency_ms = (time.perf_counter() - started) * 1000
                total_latency += latency_ms
                total_calls += 1

                usage = getattr(response, "usage_metadata", None)
                prompt_tokens = getattr(usage, "prompt_token_count", None) if usage else None
                candidates_tokens = (
                    getattr(usage, "candidates_token_count", None) if usage else None
                )
                total_tokens = getattr(usage, "total_token_count", None) if usage else None
                last_usage = {
                    "prompt_tokens": prompt_tokens,
                    "candidates_tokens": candidates_tokens,
                    "total_tokens": total_tokens,
                }
                self._stats.record(
                    model=model_name,
                    prompt_version=prompt_version,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    candidates_tokens=candidates_tokens,
                    total_tokens=total_tokens,
                )

                raw_text = (response.text or "").strip()
                if not raw_text:
                    raise GeminiSchemaError("Empty model response")

                try:
                    parsed = response_model.model_validate_json(raw_text)
                except ValidationError as ve:
                    if repair_attempts >= repairs:
                        raise GeminiSchemaError(
                            f"Schema validation failed after repairs: {ve}"
                        ) from ve
                    repair_attempts += 1
                    working_prompt = (
                        f"{prompt}\n\n"
                        "Your previous JSON did not validate against the schema. "
                        "Return corrected JSON only. Validation errors:\n"
                        f"{ve}\n"
                        f"Previous output:\n{raw_text}"
                    )
                    last_error = ve
                    continue

                return StructuredGenerationResult(
                    parsed=parsed,
                    raw_text=raw_text,
                    model_name=model_name,
                    prompt_version=prompt_version,
                    latency_ms=total_latency,
                    token_usage=last_usage,
                    api_call_count=total_calls,
                    repair_attempts=repair_attempts,
                )
            except GeminiRateLimitError:
                raise
            except GeminiProviderError as exc:
                last_error = exc
                if not exc.retryable or attempt >= retries:
                    raise
                logger.warning(
                    "Retryable Gemini error (attempt %s/%s): %s",
                    attempt + 1,
                    retries + 1,
                    mask_text(str(exc)),
                )
                self._sleep_backoff(attempt)
            except Exception as exc:  # noqa: BLE001 — classify then re-raise
                classified = self._classify_api_error(exc)
                last_error = classified
                if isinstance(classified, GeminiRateLimitError):
                    raise classified
                if not classified.retryable or attempt >= retries:
                    raise classified from exc
                logger.warning(
                    "Retryable Gemini transport error (attempt %s/%s): %s",
                    attempt + 1,
                    retries + 1,
                    mask_text(str(classified)),
                )
                self._sleep_backoff(attempt)

        raise GeminiProviderError(
            f"Gemini request failed: {mask_text(str(last_error))}",
            retryable=False,
        )


_provider_singleton: GeminiProvider | None = None


def get_gemini_provider() -> GeminiProvider:
    global _provider_singleton
    if _provider_singleton is None:
        _provider_singleton = GeminiProvider()
    return _provider_singleton


def reset_gemini_provider() -> None:
    global _provider_singleton
    _provider_singleton = None
