"""Backward-compatible re-export — Lead model lives in app.models.crm (Phase 3)."""

from app.models.crm import Lead

__all__ = ["Lead"]
