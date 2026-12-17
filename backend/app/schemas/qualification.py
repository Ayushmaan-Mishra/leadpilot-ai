"""Structured qualification extraction schemas and workflow result types."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class BudgetAvailability(str, Enum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"
    UNKNOWN = "unknown"


class PurchaseUrgency(str, Enum):
    IMMEDIATE = "immediate"
    SHORT_TERM = "short_term"
    MEDIUM_TERM = "medium_term"
    LONG_TERM = "long_term"
    UNKNOWN = "unknown"


class DecisionAuthority(str, Enum):
    DECISION_MAKER = "decision_maker"
    INFLUENCER = "influencer"
    RESEARCHER = "researcher"
    UNKNOWN = "unknown"


class ServiceFit(str, Enum):
    STRONG = "strong"
    PARTIAL = "partial"
    WEAK = "weak"
    OUT_OF_SCOPE = "out_of_scope"
    UNKNOWN = "unknown"


class PurchaseIntent(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class EvidenceItem(BaseModel):
    field: str = Field(..., description="Field this evidence supports")
    quote: str = Field(..., description="Short quote or paraphrase from the message")
    rationale: str | None = Field(
        default=None, description="Why this quote supports the field"
    )


class QualificationExtraction(BaseModel):
    """LLM structured extraction — nullable fields mean unknown, never invent."""

    customer_name: str | None = None
    email: str | None = None
    phone: str | None = None
    instagram_username: str | None = None
    company: str | None = None
    location: str | None = None
    business_requirement: str | None = None
    requested_service: str | None = None
    budget_amount: float | None = None
    budget_currency: str | None = None
    budget_availability: BudgetAvailability = BudgetAvailability.UNKNOWN
    purchase_timeline: str | None = None
    urgency: PurchaseUrgency = PurchaseUrgency.UNKNOWN
    decision_authority: DecisionAuthority = DecisionAuthority.UNKNOWN
    service_fit: ServiceFit = ServiceFit.UNKNOWN
    purchase_intent: PurchaseIntent = PurchaseIntent.UNKNOWN
    missing_critical_information: list[str] = Field(default_factory=list)
    sensitive_case_indicators: list[str] = Field(default_factory=list)
    opt_out_indicators: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    extraction_confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Overall extraction confidence 0-1"
    )
    language_detected: Literal["en", "hi", "hinglish", "other", "unknown"] = "unknown"
    notes: str | None = None

    @field_validator("budget_currency")
    @classmethod
    def normalise_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("missing_critical_information", "sensitive_case_indicators", "opt_out_indicators")
    @classmethod
    def dedupe_lists(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in value:
            key = item.strip().lower()
            if key and key not in seen:
                seen.add(key)
                out.append(item.strip())
        return out


class GuardrailFlags(BaseModel):
    prompt_injection_suspected: bool = False
    opt_out_detected: bool = False
    sensitive_case: bool = False
    human_requested: bool = False
    reasons: list[str] = Field(default_factory=list)


class ClarificationQuestion(BaseModel):
    id: str
    field: str
    language: Literal["en", "hi", "hinglish"]
    text: str
    template_id: str


class WorkflowOutcome(str, Enum):
    QUALIFIED = "qualified"
    NEEDS_CLARIFICATION = "needs_clarification"
    SENSITIVE_HUMAN_REVIEW = "sensitive_human_review"
    OPTED_OUT = "opted_out"
    LLM_FAILURE = "llm_failure"
    SCHEMA_VALIDATION_FAILURE = "schema_validation_failure"
    HUMAN_REVIEW_REQUIRED = "human_review_required"


class QualificationResult(BaseModel):
    outcome: WorkflowOutcome
    lead: dict[str, Any]
    extraction: QualificationExtraction | None = None
    guardrails: GuardrailFlags
    clarifying_questions: list[ClarificationQuestion] = Field(default_factory=list)
    conservative: bool = False
    failure_reason: str | None = None
    model_name: str | None = None
    prompt_version: str | None = None
    latency_ms: float | None = None
    token_usage: dict[str, int | None] | None = None
    api_call_count: int = 0
    processed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    workflow_path: list[str] = Field(default_factory=list)
