"""LeadPilot AI FastAPI application entrypoint (Phase 6)."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.actions_api import router as actions_router
from app.core.deployment_security import DeploymentSecurityMiddleware
from app.api.crm import router as crm_router
from app.api.evaluation import router as evaluation_router
from app.api.health import router as health_router
from app.api.qualify import router as qualify_router
from app.api.webhooks import router as webhooks_router
from app.core.config import get_settings
from app.core.database import init_db

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Agentic Lead Qualification & Automation CRM — Phase 6: "
            "evaluation harness + read-only benchmark API, plus Phase 5 dashboard "
            "and Phase 4 simulated outbound actions. Local synthetic-data demo — "
            "do not expose unauthenticated admin endpoints publicly. "
            "No real email/IG/WhatsApp/Meet delivery."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(DeploymentSecurityMiddleware)
    app.include_router(health_router)
    app.include_router(webhooks_router)
    app.include_router(qualify_router)
    app.include_router(crm_router)
    app.include_router(actions_router)
    app.include_router(evaluation_router)
    return app


app = create_app()
