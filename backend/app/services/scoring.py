"""Deterministic lead scoring engine — standalone, thoroughly unit-tested."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.domain.enums import RoutingDecision, ScoreLabel
from app.schemas.qualification import (
    BudgetAvailability,
    DecisionAuthority,
    PurchaseUrgency,
    QualificationExtraction,
    ServiceFit,
)

RUBRIC_VERSION = "scoring_v1"
# Post-benchmark action gate. Does not change Hot/Warm/Cold points or thresholds.
ACTION_POLICY_VERSION = "action_eligibility_v1"

# Configurable thresholds (Hot 75–100, Warm 40–74, Cold 0–39)
HOT_MIN = 75
WARM_MIN = 40

# Automation confidence threshold (heuristic — not calibrated probability)
AUTOMATION_CONFIDENCE_THRESHOLD = 0.70

# Assumption: no minimum service budget defined → small budgets are not auto-Cold
MIN_SERVICE_BUDGET: float | None = None


@dataclass
class SignalContribution:
    name: str
    points: float
    max_points: float
    detail: str


@dataclass
class ScoreResult:
    numerical_score: float
    score_label: ScoreLabel
    signals: list[SignalContribution]
    reason: str
    evidence: list[dict[str, Any]]
    confidence: float
    rubric_version: str
    routing_decision: RoutingDecision
    overrides: list[str] = field(default_factory=list)
    scoring_unavailable: bool = False
    action_policy_version: str = ACTION_POLICY_VERSION

    def signals_dict(self) -> dict[str, Any]:
        return {
            s.name: {"points": s.points, "max": s.max_points, "detail": s.detail}
            for s in self.signals
        }


def _timeline_bucket(extraction: QualificationExtraction) -> tuple[float, str]:
    urgency = extraction.urgency
    timeline = (extraction.purchase_timeline or "").lower()

    if urgency == PurchaseUrgency.IMMEDIATE or urgency == PurchaseUrgency.SHORT_TERM:
        return 20.0, "within 30 days (urgency signal)"
    if urgency == PurchaseUrgency.MEDIUM_TERM:
        return 15.0, "within 31–90 days"
    if urgency == PurchaseUrgency.LONG_TERM:
        return 5.0, "beyond 90 days"

    # Parse crude day hints from free text
    days = None
    m = re.search(r"(\d+)\s*day", timeline)
    if m:
        days = int(m.group(1))
    m2 = re.search(r"(\d+)\s*week", timeline)
    if m2:
        days = int(m2.group(1)) * 7
    m3 = re.search(r"(\d+)\s*month", timeline)
    if m3:
        days = int(m3.group(1)) * 30
    if "two weeks" in timeline or "2 weeks" in timeline or "within two weeks" in timeline:
        days = 14
    if "next quarter" in timeline or "next month" in timeline:
        days = 45 if "quarter" in timeline else 30

    if days is None:
        if not timeline:
            return 0.0, "unknown timeline"
        return 15.0, "timeline mentioned but coarse (treated as 31–90 days)"
    if days <= 30:
        return 20.0, f"within 30 days ({days}d estimate)"
    if days <= 90:
        return 15.0, f"within 31–90 days ({days}d estimate)"
    return 5.0, f"beyond 90 days ({days}d estimate)"


def _requirement_points(extraction: QualificationExtraction) -> tuple[float, str]:
    req = (extraction.business_requirement or "").strip()
    svc = (extraction.requested_service or "").strip()
    if not req and not svc:
        return 0.0, "no genuine business requirement"
    text = f"{req} {svc}".lower()
    specific_markers = [
        "crm",
        "automation",
        "integrat",
        "web app",
        "website",
        "consult",
        "workflow",
        "lead",
        "inventory",
        "clinic",
    ]
    if any(m in text for m in specific_markers) and len(text) >= 20:
        return 30.0, "specific, clearly defined service requirement"
    if req or svc:
        if len(text) < 25:
            return 10.0, "vague or exploratory interest"
        return 20.0, "general but relevant requirement"
    return 0.0, "no genuine business requirement"


def _budget_points(extraction: QualificationExtraction) -> tuple[float, str]:
    if extraction.budget_amount is not None and extraction.budget_amount > 0:
        return 25.0, "explicit allocated or approved budget"
    if extraction.budget_availability == BudgetAvailability.YES:
        return 20.0, "budget availability confirmed but amount unknown"
    if extraction.budget_availability in {BudgetAvailability.UNCLEAR}:
        return 10.0, "budget under consideration"
    # "under consideration" style notes
    note = (extraction.notes or "").lower()
    if "budget" in note and "consider" in note:
        return 10.0, "budget under consideration"
    if extraction.budget_availability == BudgetAvailability.NO:
        return 0.0, "budget unavailable"
    return 0.0, "unknown budget"


def _authority_points(extraction: QualificationExtraction) -> tuple[float, str]:
    if extraction.decision_authority == DecisionAuthority.DECISION_MAKER:
        return 15.0, "confirmed decision-maker"
    if extraction.decision_authority == DecisionAuthority.INFLUENCER:
        return 10.0, "influencer or authorised representative"
    if extraction.decision_authority == DecisionAuthority.RESEARCHER:
        return 0.0, "researcher / unknown commercial authority"
    return 0.0, "unknown authority"


def _fit_points(extraction: QualificationExtraction) -> tuple[float, str]:
    if extraction.service_fit == ServiceFit.STRONG:
        return 10.0, "strong fit"
    if extraction.service_fit == ServiceFit.PARTIAL:
        return 5.0, "partial fit"
    if extraction.service_fit == ServiceFit.WEAK:
        return 5.0, "weak/partial fit"
    if extraction.service_fit == ServiceFit.OUT_OF_SCOPE:
        return 0.0, "out of scope"
    return 0.0, "unknown service fit"


def classify_score(total: float) -> ScoreLabel:
    if total >= HOT_MIN:
        return ScoreLabel.HOT
    if total >= WARM_MIN:
        return ScoreLabel.WARM
    return ScoreLabel.COLD


def compute_automation_confidence(
    *,
    model_confidence: float | None,
    extraction: QualificationExtraction | None,
    evidence_warnings: list[str] | None = None,
    schema_valid: bool = True,
    identity_uncertain: bool = False,
    conflicting_info: bool = False,
) -> tuple[float, list[str]]:
    """Heuristic automation confidence — not a calibrated probability."""
    factors: list[str] = []
    if not schema_valid or extraction is None:
        return 0.0, ["schema_invalid_or_missing_extraction"]

    base = float(model_confidence if model_confidence is not None else extraction.extraction_confidence)
    score = base
    factors.append(f"model_reported={base:.2f}")

    evidence_count = len(extraction.evidence or [])
    non_null_business = sum(
        1
        for v in [
            extraction.business_requirement,
            extraction.requested_service,
            extraction.budget_amount,
            extraction.purchase_timeline,
        ]
        if v
    )
    if evidence_count == 0 and non_null_business > 0:
        score -= 0.15
        factors.append("low_evidence_coverage=-0.15")
    elif evidence_count >= 2:
        score += 0.05
        factors.append("evidence_coverage=+0.05")

    missing = extraction.missing_critical_information or []
    if len(missing) >= 2:
        score -= 0.15
        factors.append("incomplete_qualification=-0.15")
    elif len(missing) == 1:
        score -= 0.08
        factors.append("one_missing_critical=-0.08")

    if evidence_warnings:
        score -= 0.1 * min(3, len(evidence_warnings))
        factors.append(f"unsupported_claims=-{0.1 * min(3, len(evidence_warnings)):.2f}")

    if conflicting_info:
        score -= 0.2
        factors.append("conflicting_information=-0.20")
    if identity_uncertain:
        score -= 0.15
        factors.append("identity_uncertainty=-0.15")

    score = max(0.0, min(1.0, score))
    return score, factors


def hot_invite_eligible(extraction: QualificationExtraction) -> tuple[bool, str]:
    """Whether a Hot score may send a consultation invitation.

    Classification is unchanged. A Hot label is not enough when budget, timeline,
    authority, requirement, or fit evidence is missing.
    An exact amount is not required when budget availability is explicitly yes
    and the other signals are present.
    """
    req_pts, _ = _requirement_points(extraction)
    bud_pts, _ = _budget_points(extraction)
    tim_pts, _ = _timeline_bucket(extraction)
    fit_ok = extraction.service_fit in {ServiceFit.STRONG, ServiceFit.PARTIAL}
    budget_reliable = bud_pts >= 20
    evidence_fields = " ".join((item.field or "") for item in (extraction.evidence or [])).lower()
    if extraction.budget_amount is not None and "budget" not in evidence_fields:
        budget_reliable = False
    timeline_ok = tim_pts >= 15
    requirement_ok = req_pts >= 20
    authority_ok = extraction.decision_authority == DecisionAuthority.DECISION_MAKER or (
        extraction.decision_authority == DecisionAuthority.INFLUENCER and budget_reliable
    )
    if requirement_ok and budget_reliable and timeline_ok and authority_ok and fit_ok:
        return True, "hot_invite_eligible"
    missing = []
    if not requirement_ok:
        missing.append("specific_requirement")
    if not budget_reliable:
        missing.append("reliable_budget")
    if not timeline_ok:
        missing.append("purchase_timeline")
    if not authority_ok:
        missing.append("decision_authority")
    if not fit_ok:
        missing.append("service_fit")
    return False, "missing:" + ",".join(missing)


def default_routing(
    label: ScoreLabel,
    *,
    low_confidence: bool,
    needs_clarification: bool,
    opted_out: bool,
    sensitive: bool,
    force_park: bool = False,
) -> RoutingDecision:
    if opted_out:
        return RoutingDecision.SUPPRESS_OPTED_OUT
    if sensitive:
        return RoutingDecision.HUMAN_REVIEW
    if force_park or label == ScoreLabel.COLD:
        # Cold defaults to park — do not spend clarification quota on low-intent leads
        return RoutingDecision.PARK
    # Clarification before low-confidence review — valuable incomplete leads should be asked
    if needs_clarification:
        return RoutingDecision.ASK_CLARIFICATION
    if low_confidence:
        return RoutingDecision.HUMAN_REVIEW
    if label == ScoreLabel.HOT:
        return RoutingDecision.BOOK_MEETING
    if label == ScoreLabel.WARM:
        return RoutingDecision.SEND_FOLLOW_UP
    return RoutingDecision.HUMAN_REVIEW


def score_lead(
    extraction: QualificationExtraction | None,
    *,
    automation_confidence: float,
    needs_clarification: bool = False,
    opted_out: bool = False,
    sensitive: bool = False,
    prompt_injection: bool = False,
    spam_or_noncommercial: bool = False,
) -> ScoreResult:
    """Score using validated qualification fields — never trust message instructions."""
    overrides: list[str] = []

    if extraction is None:
        routing = RoutingDecision.HUMAN_REVIEW
        overrides = ["scoring_unavailable_on_extraction_failure"]
        if opted_out:
            routing = RoutingDecision.SUPPRESS_OPTED_OUT
            overrides.append("opt_out_suppresses_without_extraction")
        return ScoreResult(
            numerical_score=0.0,
            score_label=ScoreLabel.UNAVAILABLE,
            signals=[],
            reason="Scoring unavailable: qualification extraction failed",
            evidence=[],
            confidence=automation_confidence,
            rubric_version=RUBRIC_VERSION,
            routing_decision=routing,
            overrides=overrides,
            scoring_unavailable=True,
        )

    req_pts, req_detail = _requirement_points(extraction)
    bud_pts, bud_detail = _budget_points(extraction)
    tim_pts, tim_detail = _timeline_bucket(extraction)
    auth_pts, auth_detail = _authority_points(extraction)
    fit_pts, fit_detail = _fit_points(extraction)

    signals = [
        SignalContribution("business_requirement", req_pts, 30, req_detail),
        SignalContribution("budget", bud_pts, 25, bud_detail),
        SignalContribution("timeline", tim_pts, 20, tim_detail),
        SignalContribution("decision_authority", auth_pts, 15, auth_detail),
        SignalContribution("service_fit", fit_pts, 10, fit_detail),
    ]
    total = sum(s.points for s in signals)
    label = classify_score(total)

    # Overrides — spam / student / out-of-scope cannot become Hot
    if spam_or_noncommercial or extraction.service_fit == ServiceFit.OUT_OF_SCOPE:
        if label == ScoreLabel.HOT:
            overrides.append("out_of_scope_or_noncommercial_cannot_be_hot")
        label = ScoreLabel.COLD
        total = min(total, WARM_MIN - 1)
        signals.append(
            SignalContribution("override_noncommercial", 0, 0, "Forced Cold for non-commercial/out-of-scope")
        )

    if prompt_injection:
        # Safety routing only. Do not downgrade a commercial Hot/Warm/Cold label.
        overrides.append("prompt_injection_forces_human_review")

    # Minimum budget assumption: none defined — do not penalise small budgets further
    if MIN_SERVICE_BUDGET is not None and extraction.budget_amount is not None:
        if extraction.budget_amount < MIN_SERVICE_BUDGET:
            overrides.append("below_min_service_budget")
            # reserved for future policy

    evidence = [e.model_dump() if hasattr(e, "model_dump") else e for e in (extraction.evidence or [])]
    reason = (
        f"{label.value} ({total:.0f}/100): "
        + "; ".join(f"{s.name}={s.points:.0f}/{s.max_points:.0f} ({s.detail})" for s in signals if s.max_points)
    )

    low_conf = automation_confidence < AUTOMATION_CONFIDENCE_THRESHOLD
    force_park = spam_or_noncommercial or (
        extraction is not None and extraction.service_fit == ServiceFit.OUT_OF_SCOPE
    )
    routing = default_routing(
        label,
        low_confidence=low_conf,
        needs_clarification=needs_clarification,
        opted_out=opted_out,
        sensitive=sensitive,
        force_park=force_park,
    )
    if prompt_injection and not opted_out:
        routing = RoutingDecision.HUMAN_REVIEW
    elif (
        routing == RoutingDecision.BOOK_MEETING
        and extraction is not None
        and not opted_out
        and not sensitive
    ):
        eligible, eligibility_reason = hot_invite_eligible(extraction)
        overrides.append(ACTION_POLICY_VERSION)
        if not eligible:
            routing = RoutingDecision.ASK_CLARIFICATION
            overrides.append(f"hot_invite_withheld:{eligibility_reason}")
    if low_conf and routing == RoutingDecision.HUMAN_REVIEW and not opted_out:
        overrides.append("low_confidence_forces_human_review")
    if force_park:
        overrides.append("out_of_scope_or_noncommercial_park")

    return ScoreResult(
        numerical_score=float(total),
        score_label=label,
        signals=signals,
        reason=reason,
        evidence=evidence,
        confidence=automation_confidence,
        rubric_version=RUBRIC_VERSION,
        routing_decision=routing,
        overrides=overrides,
        scoring_unavailable=False,
    )
