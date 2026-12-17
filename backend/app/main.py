"""LeadPilot AI FastAPI application entrypoint (Phase 3)."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.crm import router as crm_router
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
            "Agentic Lead Qualification & Automation CRM — Phase 3: "
            "persistent CRM, deterministic scoring, dedupe, idempotency, "
            "audit/error/review queues. Local synthetic-data demo — "
            "do not expose unauthenticated admin endpoints publicly."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(webhooks_router)
    app.include_router(qualify_router)
    app.include_router(crm_router)
    return app


app = create_app()
