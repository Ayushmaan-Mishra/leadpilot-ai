"""Pydantic schema validation for qualification extraction."""

import pytest
from pydantic import ValidationError

from app.schemas.qualification import (
    BudgetAvailability,
    PurchaseIntent,
    QualificationExtraction,
)


def test_confidence_bounds():
    with pytest.raises(ValidationError):
        QualificationExtraction(
            extraction_confidence=1.5,
            budget_availability=BudgetAvailability.UNKNOWN,
            purchase_intent=PurchaseIntent.UNKNOWN,
            urgency="unknown",
            decision_authority="unknown",
            service_fit="unknown",
        )


def test_valid_minimal_extraction():
    obj = QualificationExtraction(
        extraction_confidence=0.2,
        budget_availability=BudgetAvailability.UNKNOWN,
        purchase_intent=PurchaseIntent.UNKNOWN,
        urgency="unknown",
        decision_authority="unknown",
        service_fit="unknown",
        customer_name=None,
        budget_amount=None,
    )
    assert obj.customer_name is None
    assert obj.budget_amount is None


def test_enum_validation():
    with pytest.raises(ValidationError):
        QualificationExtraction(
            extraction_confidence=0.5,
            budget_availability="maybe",  # type: ignore[arg-type]
            purchase_intent=PurchaseIntent.UNKNOWN,
            urgency="unknown",
            decision_authority="unknown",
            service_fit="unknown",
        )
