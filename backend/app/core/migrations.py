"""Safe additive migrations — never drop Phase 3 data."""

from __future__ import annotations

import logging
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Base, SchemaMigration

logger = logging.getLogger(__name__)

PHASE3 = "phase3_v1"
PHASE4 = "phase4_v1"
PHASE4_SCHEMA_REPAIR = "phase4_v1_schema_repair"


def _backup_sqlite_if_file(database_url: str, *, tag: str = "pre_phase4") -> str | None:
    if not database_url.startswith("sqlite:///"):
        return None
    path = Path(database_url.replace("sqlite:///", "", 1))
    if not path.exists() or path.stat().st_size == 0:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = path.with_name(f"{path.stem}.{tag}_{stamp}{path.suffix}")
    shutil.copy2(path, backup)
    logger.info("Backed up SQLite DB to %s", backup)
    return str(backup)


def _add_column_if_missing(engine: Engine, table: str, column: str, col_type_sql: str) -> bool:
    insp = inspect(engine)
    if table not in insp.get_table_names():
        return False
    existing = {c["name"] for c in insp.get_columns(table)}
    if column in existing:
        return False
    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type_sql}"))
    logger.info("Added column %s.%s", table, column)
    return True


def _lead_columns(engine: Engine) -> set[str]:
    insp = inspect(engine)
    if "leads" not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns("leads")}


def repair_legacy_leads_schema(engine: Engine, db: Session, *, database_url: str) -> dict:
    """Upgrade Phase-1-shaped leads tables to the Phase 3/4 model without deleting rows.

    Early scaffolding used contact_name/contact_email/source. Phase 3 expects
    public_id/customer_name/email/primary_source. create_all cannot alter existing
    SQLite tables, so we add missing columns and backfill required fields.

    When the legacy table has zero rows, rebuild it from SQLAlchemy metadata so
    obsolete NOT NULL columns (e.g. `source`) do not block inserts.
    """
    result: dict = {
        "backed_up_to": None,
        "columns_added": [],
        "rows_backfilled": 0,
        "rebuilt_empty_table": False,
    }
    cols = _lead_columns(engine)
    if not cols:
        Base.metadata.create_all(bind=engine)
        return result
    # Modern schema: has primary_source and no Phase-1 `source` column
    if "primary_source" in cols and "source" not in cols:
        return result

    result["backed_up_to"] = _backup_sqlite_if_file(database_url, tag="pre_leads_repair")

    with engine.begin() as conn:
        lead_count = conn.execute(text("SELECT COUNT(*) FROM leads")).scalar() or 0

    # Empty or Phase-1-shaped table: rebuild from metadata, optionally copying rows
    if "source" in cols:
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys=OFF"))
            if lead_count > 0:
                conn.execute(text("ALTER TABLE leads RENAME TO leads_legacy_phase1"))
            else:
                conn.execute(text("DROP TABLE IF EXISTS leads"))
            conn.execute(text("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables["leads"]])
        result["rebuilt_empty_table"] = lead_count == 0
        if lead_count > 0:
            with engine.begin() as conn:
                legacy_cols = {c["name"] for c in inspect(engine).get_columns("leads_legacy_phase1")}
                rows = conn.execute(text("SELECT * FROM leads_legacy_phase1")).mappings().all()
                for row in rows:
                    pid = str(uuid.uuid4())
                    source = row.get("source") or "website"
                    conn.execute(
                        text(
                            """
                            INSERT INTO leads (
                              id, public_id, primary_source, sources_json, customer_name, email,
                              email_normalised, status, original_enquiry, opted_out,
                              scoring_unavailable, clarification_attempt, created_at, updated_at
                            ) VALUES (
                              :id, :pid, :source, :sources, :cname, :email, :email_norm, :status,
                              :enquiry, 0, 0, 0, :created_at, :updated_at
                            )
                            """
                        ),
                        {
                            "id": row["id"],
                            "pid": pid,
                            "source": source,
                            "sources": f'["{source}"]',
                            "cname": row.get("contact_name") or row.get("customer_name"),
                            "email": row.get("contact_email") or row.get("email"),
                            "email_norm": (
                                (row.get("contact_email") or row.get("email") or "").lower() or None
                            ),
                            "status": row.get("status") or "NEW",
                            "enquiry": row.get("raw_payload") or row.get("original_enquiry"),
                            "created_at": row.get("created_at")
                            or datetime.now(timezone.utc).isoformat(),
                            "updated_at": row.get("updated_at")
                            or datetime.now(timezone.utc).isoformat(),
                        },
                    )
                    result["rows_backfilled"] += 1
                # Keep legacy table as forensic backup inside the DB
                _ = legacy_cols
        versions = {v for (v,) in db.execute(select(SchemaMigration.version)).all()}
        if PHASE4_SCHEMA_REPAIR not in versions:
            db.add(SchemaMigration(version=PHASE4_SCHEMA_REPAIR, applied_at=datetime.now(timezone.utc)))
            db.commit()
        # Mark repair even if version already present (re-run after partial ADD COLUMN)
        if PHASE4_SCHEMA_REPAIR in versions:
            db.commit()
        logger.info("Rebuilt legacy leads table: %s", result)
        return result

    additions = [
        ("public_id", "VARCHAR(36)"),
        ("primary_source", "VARCHAR(64)"),
        ("sources_json", "JSON"),
        ("customer_name", "VARCHAR(255)"),
        ("email", "VARCHAR(255)"),
        ("email_normalised", "VARCHAR(255)"),
        ("phone", "VARCHAR(64)"),
        ("phone_normalised", "VARCHAR(32)"),
        ("instagram_user_id", "VARCHAR(128)"),
        ("instagram_username", "VARCHAR(255)"),
        ("company", "VARCHAR(255)"),
        ("location", "VARCHAR(255)"),
        ("original_enquiry", "TEXT"),
        ("extracted_fields_json", "JSON"),
        ("numerical_score", "FLOAT"),
        ("score_label", "VARCHAR(32)"),
        ("score_reason", "TEXT"),
        ("confidence", "FLOAT"),
        ("signals_json", "JSON"),
        ("evidence_json", "JSON"),
        ("owner", "VARCHAR(255)"),
        ("routing_decision", "VARCHAR(64)"),
        ("opted_out", "BOOLEAN DEFAULT 0"),
        ("scoring_unavailable", "BOOLEAN DEFAULT 0"),
        ("clarification_expires_at", "DATETIME"),
        ("clarification_attempt", "INTEGER DEFAULT 0"),
        ("last_interaction_at", "DATETIME"),
    ]
    for name, sql_type in additions:
        if _add_column_if_missing(engine, "leads", name, sql_type):
            result["columns_added"].append(name)

    # Backfill required identity fields from legacy columns when present
    with engine.begin() as conn:
        rows = conn.execute(text("SELECT id, source, contact_name, contact_email, status FROM leads")).mappings().all()
        for row in rows:
            pid = str(uuid.uuid4())
            source = row["source"] or "website"
            conn.execute(
                text(
                    """
                    UPDATE leads SET
                      public_id = COALESCE(public_id, :pid),
                      primary_source = COALESCE(primary_source, :source),
                      sources_json = COALESCE(sources_json, :sources),
                      customer_name = COALESCE(customer_name, :cname),
                      email = COALESCE(email, :email),
                      email_normalised = COALESCE(email_normalised, :email_norm),
                      opted_out = COALESCE(opted_out, 0),
                      scoring_unavailable = COALESCE(scoring_unavailable, 0),
                      clarification_attempt = COALESCE(clarification_attempt, 0),
                      status = COALESCE(status, 'NEW')
                    WHERE id = :id
                    """
                ),
                {
                    "id": row["id"],
                    "pid": pid,
                    "source": source,
                    "sources": f'["{source}"]',
                    "cname": row["contact_name"],
                    "email": row["contact_email"],
                    "email_norm": (row["contact_email"] or "").lower() or None,
                },
            )
            result["rows_backfilled"] += 1

        # Any remaining NULLs for NOT NULL-ish fields on empty-ish rows
        conn.execute(
            text(
                """
                UPDATE leads SET
                  public_id = COALESCE(public_id, lower(hex(randomblob(16)))),
                  primary_source = COALESCE(primary_source, COALESCE(source, 'website')),
                  sources_json = COALESCE(sources_json, '["website"]'),
                  opted_out = COALESCE(opted_out, 0),
                  scoring_unavailable = COALESCE(scoring_unavailable, 0),
                  clarification_attempt = COALESCE(clarification_attempt, 0)
                WHERE public_id IS NULL OR primary_source IS NULL
                """
            )
        )

    versions = {v for (v,) in db.execute(select(SchemaMigration.version)).all()}
    if PHASE4_SCHEMA_REPAIR not in versions:
        db.add(SchemaMigration(version=PHASE4_SCHEMA_REPAIR, applied_at=datetime.now(timezone.utc)))
        db.commit()
    logger.info("Repaired legacy leads schema: %s", result)
    return result


def apply_phase4_migrations(engine: Engine, db: Session, *, database_url: str) -> dict:
    """Create new Phase 4 tables and add additive columns. Preserves existing rows."""
    result: dict = {"backed_up_to": None, "applied": [], "leads_repair": None}

    versions = {v for (v,) in db.execute(select(SchemaMigration.version)).all()}

    # Always ensure metadata tables exist (idempotent)
    Base.metadata.create_all(bind=engine)

    # Repair Phase-1 scaffolding DBs even if phase4 was stamped early
    result["leads_repair"] = repair_legacy_leads_schema(engine, db, database_url=database_url)

    if PHASE4 not in versions:
        result["backed_up_to"] = _backup_sqlite_if_file(database_url)

        _add_column_if_missing(engine, "leads", "clarification_expires_at", "DATETIME")
        _add_column_if_missing(engine, "leads", "clarification_attempt", "INTEGER DEFAULT 0")
        _add_column_if_missing(engine, "conversations", "phase", "VARCHAR(64) DEFAULT 'idle'")

        Base.metadata.create_all(bind=engine)

        db.add(SchemaMigration(version=PHASE4, applied_at=datetime.now(timezone.utc)))
        if PHASE3 not in versions:
            db.add(SchemaMigration(version=PHASE3, applied_at=datetime.now(timezone.utc)))
        db.commit()
        result["applied"].append(PHASE4)
        logger.info("Applied migration %s", PHASE4)
    else:
        Base.metadata.create_all(bind=engine)
        # Still ensure clarification columns exist
        _add_column_if_missing(engine, "leads", "clarification_expires_at", "DATETIME")
        _add_column_if_missing(engine, "leads", "clarification_attempt", "INTEGER DEFAULT 0")
        _add_column_if_missing(engine, "conversations", "phase", "VARCHAR(64) DEFAULT 'idle'")

    return result
