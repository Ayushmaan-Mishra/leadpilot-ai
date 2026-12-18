"""Bind an isolated SQLite database so evaluation never touches the dashboard CRM file."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def bind_isolated_database(db_path: Path, *, prompt_version: str | None = None) -> str:
    """Rebind the application engine to a throwaway SQLite file and create schema."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{db_path.resolve().as_posix()}"
    os.environ["DATABASE_URL"] = url
    if prompt_version:
        os.environ["QUALIFICATION_PROMPT_VERSION"] = prompt_version

    from app.core.config import get_settings
    from app.core import database as dbmod
    from app.models import Base, SchemaMigration
    from app.core.migrations import PHASE4, apply_phase4_migrations
    from datetime import datetime, timezone
    from sqlalchemy import select

    get_settings.cache_clear()
    settings = get_settings()
    resolved = settings.resolved_database_url()
    engine = create_engine(resolved, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    dbmod.engine = engine
    dbmod.SessionLocal = SessionLocal
    dbmod.DATABASE_URL = resolved

    with SessionLocal() as db:
        existing_p3 = db.scalar(select(SchemaMigration).where(SchemaMigration.version == "phase3_v1"))
        if existing_p3 is None:
            db.add(SchemaMigration(version="phase3_v1", applied_at=datetime.now(timezone.utc)))
            db.commit()
        apply_phase4_migrations(engine, db, database_url=resolved)
        existing_p4 = db.scalar(select(SchemaMigration).where(SchemaMigration.version == PHASE4))
        if existing_p4 is None:
            db.add(SchemaMigration(version=PHASE4, applied_at=datetime.now(timezone.utc)))
            db.commit()
    return resolved
