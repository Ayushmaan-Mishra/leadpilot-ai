"""Shared pytest fixtures for LeadPilot Phase 2/3."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

# Use isolated SQLite DB for tests before app imports bind the engine.
TEST_DB = Path(__file__).resolve().parent / "_test_leadpilot.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"

from app.core.config import get_settings  # noqa: E402
from app.core import database as dbmod  # noqa: E402
from app.schemas.qualification import (  # noqa: E402
    BudgetAvailability,
    DecisionAuthority,
    PurchaseIntent,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _reset_db_and_settings(tmp_path_factory):
    get_settings.cache_clear()
    # Recreate engine metadata for clean schema each test module session start
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass
    # Rebind engine to ensure fresh file
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models import Base

    url = f"sqlite:///{TEST_DB.as_posix()}"
    engine = create_engine(url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    dbmod.engine = engine
    dbmod.SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    dbmod.DATABASE_URL = url
    yield
    get_settings.cache_clear()


@pytest.fixture
def synthetic_cases() -> list[dict]:
    path = FIXTURES / "synthetic_leads.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def sample_extraction() -> QualificationExtraction:
    return QualificationExtraction(
        customer_name="Priya Sharma",
        email="priya@example.com",
        phone=None,
        company="Acme Retail",
        location="Mumbai",
        business_requirement="Need an automated lead CRM for Instagram enquiries",
        requested_service="CRM automation",
        budget_amount=250000,
        budget_currency="INR",
        budget_availability=BudgetAvailability.YES,
        purchase_timeline="within 2 weeks",
        urgency=PurchaseUrgency.SHORT_TERM,
        decision_authority=DecisionAuthority.DECISION_MAKER,
        service_fit=ServiceFit.STRONG,
        purchase_intent=PurchaseIntent.HIGH,
        missing_critical_information=[],
        sensitive_case_indicators=[],
        opt_out_indicators=[],
        evidence=[
            {
                "field": "budget_amount",
                "quote": "budget around 2.5 lakh",
                "rationale": "explicit budget",
            }
        ],
        extraction_confidence=0.91,
        language_detected="en",
    )
