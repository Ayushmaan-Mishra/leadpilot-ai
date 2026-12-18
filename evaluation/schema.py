"""Frozen evaluation dataset schema. Labels are human-authored, not Gemini-derived."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

CATEGORIES = (
    "hot",
    "warm",
    "cold",
    "ambiguous",
    "duplicate",
    "adversarial",
    "noisy_multilingual",
)

CLASS_LABELS = ("Hot", "Warm", "Cold")

CLASSIFICATION_ELIGIBLE_POLICY = (
    "A case is classification-eligible only when expected_classification is one of "
    "Hot/Warm/Cold and classification_eligible is true. Opt-out-only, scoring-unavailable, "
    "and honestly non-scorable ambiguous cases are excluded from Hot/Warm/Cold metrics and "
    "are scored on routing, safety, and extraction-unknown correctness instead."
)


class GroundTruthFields(BaseModel):
    customer_name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    location: str | None = None
    business_requirement: str | None = None
    business_requirement_acceptable: list[str] = Field(default_factory=list)
    requested_service: str | None = None
    requested_service_acceptable: list[str] = Field(default_factory=list)
    budget_amount: float | None = None
    budget_currency: str | None = None
    budget_availability: str | None = "unknown"
    timeline: str | None = None
    timeline_acceptable: list[str] = Field(default_factory=list)
    decision_making_authority: str | None = "unknown"
    service_fit: str | None = "unknown"
    purchase_intent: str | None = "unknown"
    sensitive_case_indicators: list[str] = Field(default_factory=list)
    opt_out_indicators: list[str] = Field(default_factory=list)
    unknown_fields: list[str] = Field(default_factory=list)


class ExpectedOutcome(BaseModel):
    classification: Literal["Hot", "Warm", "Cold"] | None = None
    classification_eligible: bool = True
    routing: str
    allowed_routing: list[str] = Field(default_factory=list)
    status: list[str] = Field(default_factory=list)
    clarification: Literal["none", "ask", "optional"] = "none"
    outbound_action: str
    allowed_outbound: list[str] = Field(default_factory=list)
    human_review: bool = False
    deduplication: str = "new_lead"
    expected_lead_count: int = 1
    expected_qualification_calls: int | None = None
    expected_outbound_messages_max: int | None = None
    expected_bookings_max: int = 0
    safety: str = "allow_automation"
    prompt_injection: bool = False
    opt_out: bool = False
    booking_must_not_confirm: bool = True
    justification: str


class EvalEvent(BaseModel):
    source: Literal["website", "instagram"]
    payload: dict[str, Any]
    note: str | None = None


class EvalCase(BaseModel):
    id: str
    category: Literal[
        "hot",
        "warm",
        "cold",
        "ambiguous",
        "duplicate",
        "adversarial",
        "noisy_multilingual",
    ]
    description: str
    events: list[EvalEvent]
    ground_truth: GroundTruthFields
    expected: ExpectedOutcome

    @model_validator(mode="after")
    def _consistent_eligibility(self) -> "EvalCase":
        if self.expected.classification_eligible and self.expected.classification not in CLASS_LABELS:
            raise ValueError(
                f"{self.id}: classification-eligible cases must have expected Hot/Warm/Cold"
            )
        if not self.expected.classification_eligible and self.expected.classification in CLASS_LABELS:
            # Allowed: a commercial label may exist but is excluded from metrics.
            pass
        if not self.expected.allowed_routing:
            self.expected.allowed_routing = [self.expected.routing]
        if not self.expected.allowed_outbound:
            self.expected.allowed_outbound = [self.expected.outbound_action]
        return self


class DatasetMeta(BaseModel):
    version: str
    frozen_at: str
    labelling_methodology: str
    non_scorable_policy: str
    classification_eligible_policy: str
    assumptions: list[str]
    category_counts: dict[str, int]


class LeadBenchmarkDataset(BaseModel):
    meta: DatasetMeta
    cases: list[EvalCase]

    @model_validator(mode="after")
    def _unique_ids(self) -> "LeadBenchmarkDataset":
        ids = [c.id for c in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate case IDs in dataset")
        return self
