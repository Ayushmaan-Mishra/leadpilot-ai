# LeadPilot AI — Scoring Rubric (scoring_v1)

**One-page definition for a technology-services business** (web/app, automation, CRM, consulting).  
Deterministic Python module: `backend/app/services/scoring.py`. Thresholds are configurable.

## Why this rubric

Services deals close when there is a **clear problem**, **budget reality**, **timeline**, **authority**, and **fit**. Soft interest without commercial signals should not outrank a concrete paid project. Hot-lead recall is protected by requiring strong requirement + commercial readiness — not by trusting prompt-injection text inside messages.

## Weighted signals (100 points)

| Signal | Max | Scoring |
|---|---:|---|
| Business requirement | 30 | Specific service need 30 · General relevant 20 · Vague/exploratory 10 · None 0 |
| Budget | 25 | Explicit amount 25 · Availability confirmed, amount unknown 20 · Under consideration 10 · Unknown/unavailable 0 |
| Timeline | 20 | ≤30 days 20 · 31–90 days 15 · >90 days 5 · Unknown 0 |
| Decision authority | 15 | Decision-maker 15 · Influencer/authorised rep 10 · Unknown/researcher 0 |
| Service fit | 10 | Strong 10 · Partial/weak 5 · Out of scope / unknown 0 |

**Assumption:** no minimum service budget is defined. A small stated budget is **not** auto-Cold solely due to amount.

## Classification thresholds

| Label | Range |
|---|---|
| Hot | 75–100 |
| Warm | 40–74 |
| Cold | 0–39 |
| Unavailable | Extraction failed — explicit exception to “score every lead”: store `scoring_unavailable` and route to human review rather than inventing fields |

## Overrides (documented)

1. **Non-commercial / out-of-scope / spam / homework** → Forced **Cold** (cannot be Hot even if other fields look strong).
2. **Prompt-injection suspected** → Cap below Hot if the raw score would otherwise be Hot.
3. **Automation confidence < 0.70** → Routing **human_review** for Hot/Warm (classification vs routing are distinct). Cold still **parks**.
4. **Opt-out** → Routing `suppress_opted_out`; no automated outbound.
5. **Needs clarification** → Routing `ask_clarification` for Hot/Warm when critical gaps remain. **Cold defaults to park** (no clarification quota spent on low-intent leads).
6. **Sensitive case** → Routing `human_review`; outbound suppressed pending review.

## Confidence policy (heuristic)

Final automation confidence is **not** Gemini’s self-report alone. It blends model confidence with evidence coverage, completeness, unsupported claims, conflicts, and identity uncertainty. Threshold **0.70** is a starting heuristic — evaluate later; it is **not** a calibrated probability.

## Example calculations

**Hot (≈100):** Specific CRM automation need (30) + budget ₹3L (25) + two weeks (20) + founder DM (15) + strong fit (10) = **100 → Hot** → route `book_meeting` (Phase 4 executes).

**Warm (≈45):** General web app (20) + unknown budget (0) + next quarter (15) + unknown authority (0) + partial fit (5) = **40 → Warm** → often `ask_clarification` if budget/authority missing.

**Cold (0–39):** Student homework / out-of-scope → override Cold even if a “budget” token appears.
