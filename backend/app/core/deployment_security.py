"""Optional API-key gate and coarse rate limits for public hosting."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings

logger = logging.getLogger(__name__)

API_KEY_HEADER = "x-leadpilot-api-key"

# Read-only benchmark artifacts and health probes stay public when a deployment key is set.
PUBLIC_PATH_PREFIXES = (
    "/health",
    "/api/evaluation/",
)

_WRITE_RATE_LOCK = Lock()
_WRITE_TIMESTAMPS: dict[str, deque[float]] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def _is_public_path(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in PUBLIC_PATH_PREFIXES)


def _write_rate_ok(ip: str, *, limit: int, window_seconds: int = 60) -> bool:
    now = time.monotonic()
    cut = now - window_seconds
    with _WRITE_RATE_LOCK:
        bucket = _WRITE_TIMESTAMPS[ip]
        while bucket and bucket[0] < cut:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


class DeploymentSecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        path = request.url.path
        method = request.method.upper()

        if method == "OPTIONS":
            return await call_next(request)

        if not settings.deployment_api_key:
            return await call_next(request)

        if _is_public_path(path):
            return await call_next(request)

        if settings.deployment_hide_openapi and path in {"/docs", "/openapi.json", "/redoc"}:
            return JSONResponse(status_code=404, content={"detail": "Not found"})

        provided = request.headers.get(API_KEY_HEADER, "")
        if provided != settings.deployment_api_key:
            return JSONResponse(status_code=401, content={"detail": "Missing or invalid API key"})

        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            ip = _client_ip(request)
            if not _write_rate_ok(ip, limit=settings.deployment_write_rate_limit_per_minute):
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})

        return await call_next(request)