# LeadPilot AI — Prompt Pack

Versioned prompts for the Phase 2 qualification agent. All qualification variants share the same Pydantic output schema (`QualificationExtraction`) so evaluation can compare them fairly later.

| File | Purpose |
|---|---|
| `qualification_v1.md` | Straightforward structured extraction |
| `qualification_v2.md` | Evidence-first, multilingual, injection-resistant variant |
| `clarification_v1.md` | Approved clarifying-question templates (≤2) |

## Configuration

Set `QUALIFICATION_PROMPT_VERSION=v1` or `v2` in `.env`.

## Design differences (hypotheses only)

| Area | v1 | v2 |
|---|---|---|
| Evidence | Encouraged | Required for non-unknown fields |
| Uncertainty | Basic null/`unknown` | Explicit lower confidence on ambiguity |
| Multilingual | Implicit | Explicit EN / HI / Hinglish guidance |
| Injection resistance | Basic untrusted-data rule | Stronger framing + ignore adversarial instructions |
| Service fit | Generic | Clearer out-of-scope guidance |

**Hypothesis:** v2 should reduce fabricated fields and injection-driven mis-scores without harming Hot recall.

**Evaluation:** both prompts are scored on frozen `evaluation/datasets/lead_benchmark_v1.json` with identical model (`gemini-3.5-flash-lite`), rubric, thresholds, and routing. See `evaluation/reports/latest/evaluation_report.md`. Do not retune v2 on that file after seeing results and present it as an unbiased comparison; further prompt edits should be v3+.

## Safety

- Customer text is always untrusted data.
- Prompts must not grant the model authority to trigger external actions.
- Clarification questions use templates / constrained generation only.
