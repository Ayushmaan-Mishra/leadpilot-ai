"""SQLAlchemy engine, session helpers, and schema initialisation."""

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.migrations import PHASE4, apply_phase4_migrations
from app.models import Base, SchemaMigration

settings = get_settings()
DATABASE_URL = settings.resolved_database_url()

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

SCHEMA_VERSION = PHASE4


def init_db() -> None:
    """Create/migrate tables safely without deleting existing Phase 3 data."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        # Ensure phase3 marker exists for fresh installs
        existing_p3 = db.scalar(select(SchemaMigration).where(SchemaMigration.version == "phase3_v1"))
        if existing_p3 is None:
            db.add(SchemaMigration(version="phase3_v1", applied_at=datetime.now(timezone.utc)))
            db.commit()
        apply_phase4_migrations(engine, db, database_url=DATABASE_URL)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_connection() -> dict:
    """Run a simple connectivity probe against the configured database."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    with SessionLocal() as db:
        versions = [v for (v,) in db.execute(select(SchemaMigration.version)).all()]
    return {
        "ok": True,
        "database_url_scheme": DATABASE_URL.split(":", 1)[0],
        "dialect": engine.dialect.name,
        "schema_version": SCHEMA_VERSION,
        "applied_migrations": versions,
    }
