"""SQLAlchemy engine, session helpers, and schema initialisation."""

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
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

SCHEMA_VERSION = "phase3_v1"


def init_db() -> None:
    """Create tables if they do not exist and record schema version."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        existing = db.scalar(
            select(SchemaMigration).where(SchemaMigration.version == SCHEMA_VERSION)
        )
        if existing is None:
            db.add(
                SchemaMigration(
                    version=SCHEMA_VERSION,
                    applied_at=datetime.now(timezone.utc),
                )
            )
            db.commit()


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
    return {
        "ok": True,
        "database_url_scheme": DATABASE_URL.split(":", 1)[0],
        "dialect": engine.dialect.name,
        "schema_version": SCHEMA_VERSION,
    }
