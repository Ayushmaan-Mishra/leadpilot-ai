"""Health and database connectivity endpoints."""

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.database import check_db_connection

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "phase": 3,
        "llm_provider": settings.llm_provider,
        "demo_mode": settings.demo_mode,
        "gemini_model": settings.gemini_model or None,
        "gemini_model_configured": bool(settings.gemini_model),
        "gemini_api_key_configured": bool(settings.gemini_api_key),
        "qualification_prompt_version": settings.qualification_prompt_version,
    }


@router.get("/health/db")
def health_db() -> dict:
    try:
        details = check_db_connection()
        return {"status": "ok", "database": details}
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={"status": "error", "message": "Database connectivity failed", "error": str(exc)},
        ) from exc
