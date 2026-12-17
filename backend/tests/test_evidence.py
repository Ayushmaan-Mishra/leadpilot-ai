"""Evidence validation against customer messages."""

from app.schemas.qualification import (
    BudgetAvailability,
    DecisionAuthority,
    PurchaseIntent,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
)
from app.services.evidence import quote_supported, validate_evidence


def test_quote_supported_exact():
    assert quote_supported("budget around 2.5 lakh", "We have budget around 2.5 lakh INR")


def test_unsupported_evidence_removed():
    extraction = QualificationExtraction(
        budget_amount=999999,
        budget_availability=BudgetAvailability.YES,
        urgency=PurchaseUrgency.UNKNOWN,
        decision_authority=DecisionAuthority.UNKNOWN,
        service_fit=ServiceFit.UNKNOWN,
        purchase_intent=PurchaseIntent.UNKNOWN,
        extraction_confidence=0.9,
        evidence=[
            {
                "field": "budget_amount",
                "quote": "completely fabricated quote that is not in the message",
                "rationale": "bad",
            }
        ],
    )
    validated, warnings = validate_evidence(
        extraction, "We need a simple website redesign next month."
    )
    assert warnings
    assert validated.evidence == []
    assert validated.extraction_confidence < 0.9
