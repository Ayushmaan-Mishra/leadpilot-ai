"""Deployment API-key middleware."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.deployment_security import DeploymentSecurityMiddleware


def test_public_health_without_key(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_API_KEY", "test-secret-key")
    from app.core.config import get_settings

    get_settings.cache_clear()

    app = FastAPI()
    app.add_middleware(DeploymentSecurityMiddleware)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/crm/stats")
    def stats():
        return {"leads": 0}

    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/api/crm/stats").status_code == 401
    assert client.get("/api/crm/stats", headers={"x-leadpilot-api-key": "test-secret-key"}).status_code == 200
    get_settings.cache_clear()
    monkeypatch.delenv("DEPLOYMENT_API_KEY", raising=False)