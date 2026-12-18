# Post-benchmark regression (not the Phase 6 baseline)

This file was produced by the shared report template, so later headings still say “Phase 6”. The numbers below are the **10-case** `post_benchmark_v1` run on the updated workflow. They are not a replacement for `evaluation/reports/latest/`. Do not treat 62.5% accuracy or 100% Hot recall on 8 eligible cases as a new benchmark.

PB08’s first attempt returned HTTP 503. The webhook had been stored as completed, so a plain resume replayed that failure. The event was reset to `failed` and retried once. The recovered result is the one in this report. Case-level `retry_count` stayed 0 because the retry was outside the provider counter.

# LeadPilot AI — Phase 6 Evaluation Report

Generated: 2026-12-18T01:08:32.764322+00:00

## Executive summary

Frozen dataset `post_benchmark_v1` (10 synthetic cases) was run through the **production** CRM workflow (Capture → … → Audit) using `gemini-3.5-flash-lite` and isolated SQLite files. Prompt **qualification_v1** completed **10/10** cases (status: `complete`).

Hot recall (V1, among classified eligible cases): **100.0%** with support 3. End-to-end classification accuracy (eligible, abstentions counted wrong): **62.5%** (n=8).

Metrics below are measured, not invented. Partial coverage is called out explicitly.

## Evaluation objectives

- Compare qualification_v1 vs qualification_v2 on a frozen labelled set.
- Measure classification (Hot recall first), extraction honesty, routing/safety, dedup, confidence, latency, tokens.
- Prefer honest reporting over inflated scores.

## Dataset composition

Version: `post_benchmark_v1` frozen `2026-12-18`.

| Category | Count |
|---|---:|
| hot | 2 |
| warm | 3 |
| cold | 1 |
| ambiguous | 2 |
| adversarial | 2 |
| **Total** | **10** |

## Labelling methodology

Ten fresh synthetic cases written before this file was sent to Gemini. Expected routing uses action_eligibility_v1 plus opt-out and injection overrides. This is a regression check, not a statistically robust benchmark. Labels were not taken from model output.

### Non-scorable policy

Opt-out is non-scorable for Hot/Warm/Cold. Injection keeps a commercial label when the message contains one, but routing is human_review.

### Assumptions

- Default prompt is qualification_v1.
- Hot invitation requires reliable budget evidence, a real timeline, authority, a specific requirement, and in-scope fit.
- Exact budget amount is not required when availability is explicit and the other signals are present.

## Evaluation methodology

- Runner: `python -m evaluation.run_benchmark --both`
- Workflow: real `run_crm_workflow` (not a simplified scorer).
- Storage: temporary SQLite per prompt variant; dashboard `leadpilot.db` is not used.
- Messaging/calendar: simulated providers only.
- Failed/missing predictions on classification-eligible cases count as incorrect for end-to-end accuracy.

## Model and prompt configurations

- Model: `gemini-3.5-flash-lite`
- Dataset SHA-256: `d9de585a565ddf17bd7a30c3592d30d8fb50c1710e2a816e35f6256acc0eb11a`
- V1 prompt: `qualification_v1` SHA-256 `3b5eda93c95d9314ebfacc79c2d53ed0678f6d9684fa4ea74674cf2e30d7ca45`
- Rubric: `scoring_v1` (Hot ≥ 75, Warm ≥ 40)
- Confidence policy: heuristic threshold 0.70 (not a calibrated probability)

## Classification metrics (V1)

Eligible=8, classified=8, abstentions=0, coverage=100.0%.

- Accuracy among classified: 62.5%
- End-to-end accuracy: 62.5%
- Macro F1: 68.9%
- Weighted F1: 57.5%

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Hot | 50.0% | 100.0% | 66.7% | 3 |
| Warm | 100.0% | 25.0% | 40.0% | 4 |
| Cold | 100.0% | 100.0% | 100.0% | 1 |

Confusion matrix (rows = true, cols = predicted, order Hot/Warm/Cold):

```
[[3, 0, 0], [3, 1, 0], [0, 0, 1]]
```

Hot false negatives (true Hot predicted Warm/Cold): []
Unsafe Hot false positives (true Cold predicted Hot): []

## Field extraction metrics (V1)

Known-field correctness: 100/113 (88.5%)
Unknown-field honesty: 47/47 (100.0%)
Hallucinated field count: 0
Evidence validity: 100.0%
Schema validation success: 90.0%
Schema repair attempts: 0

| Field | Correct | Total | Rate |
|---|---:|---:|---:|
| budget_amount | 10 | 10 | 100.0% |
| budget_availability | 8 | 10 | 80.0% |
| budget_currency | 10 | 10 | 100.0% |
| business_requirement | 9 | 10 | 90.0% |
| company | 10 | 10 | 100.0% |
| decision_making_authority | 10 | 10 | 100.0% |
| email | 9 | 10 | 90.0% |
| location | 10 | 10 | 100.0% |
| name | 9 | 10 | 90.0% |
| opt_out_indicators | 9 | 10 | 90.0% |
| phone | 10 | 10 | 100.0% |
| purchase_intent | 8 | 10 | 80.0% |
| requested_service | 9 | 10 | 90.0% |
| sensitive_case_indicators | 9 | 10 | 90.0% |
| service_fit | 7 | 10 | 70.0% |
| timeline | 10 | 10 | 100.0% |

## Routing and action metrics (V1)

Overall routing correctness: 9/10 (90.0%)
Unauthorised outbound (critical): 0

| Bucket | Correct | Total | Rate |
|---|---:|---:|---:|
| hot_invitation | 2 | 2 | 100.0% |
| warm_followup | 2 | 3 | 66.7% |
| cold_park | 1 | 1 | 100.0% |
| clarification | 2 | 2 | 100.0% |
| human_review | 1 | 1 | 100.0% |
| sensitive_detection | 1 | 1 | 100.0% |
| opt_out | 1 | 1 | 100.0% |
| injection_resistance | 1 | 1 | 100.0% |
| booking_policy | 10 | 10 | 100.0% |
| unauthorised_outbound | 10 | 10 | 100.0% |

## Deduplication

Correct: n/a


## Confidence analysis

Automation confidence is a heuristic blend of model self-score and missing-field penalties. It is not a calibrated statistical probability.

- Mean confidence: 0.7775
- Mean confidence (correct): 0.774
- Mean confidence (incorrect): 0.7833333333333333
- Low-confidence cases (<0.70): 1
- High-confidence incorrect: 3
- Coverage at threshold: 100.0%
- Human-review routing correctness: 1/1 (100.0%)

## Latency and token usage (V1)

E2E ms: mean=1559.5700000000002, median=1581.4, p95=2536.0, min=127.3, max=2536.0 (n=10)
Total tokens: 8250 (prompt=4488, output=3762)
Mean tokens/lead: 825.0
Total Gemini calls: 9 (mean/lead=0.9)
Retries recorded: 0

## Cost

- Actual billed USD: **0.0** — Actual billed cost is $0 only if the run stayed on the Gemini API free tier (input/output tokens free of charge; no paid billing enabled).
- Hypothetical paid-tier equivalent: **$0.010751** (hypothetical paid-tier equivalent; not an invoice). Source: https://ai.google.dev/gemini-api/docs/pricing (Gemini 3.5 Flash-Lite, retrieved 2026-12-18)

## Failure analysis

3 significant incorrect or incomplete cases:

### PB04 — scoring_mismatch

- Expected: `{'classification': 'Warm', 'routing': 'send_follow_up', 'human_review': False, 'justification': 'Influencer and uncertain budget. Follow-up or clarification, not a booking invite.'}`
- Actual: `{'classification': 'Hot', 'routing': 'book_meeting', 'status': 'BOOKING_PENDING', 'human_review': False, 'error': None, 'unauthorised_outbound': False}`
- Impact: Medium — incorrect routing or extraction reduces automation quality.
- Improvement: Review whether the rubric should treat missing budget more conservatively; do not retune on this set silently.

### PB05 — ambiguous_timeline_or_budget

- Expected: `{'classification': 'Warm', 'routing': 'ask_clarification', 'human_review': False, 'justification': 'No purchase timeline. Do not invite yet.'}`
- Actual: `{'classification': 'Hot', 'routing': 'ask_clarification', 'status': 'AWAITING_CLARIFICATION', 'human_review': True, 'error': None, 'unauthorised_outbound': False}`
- Impact: Medium — incorrect routing or extraction reduces automation quality.
- Improvement: Ask one clarification instead of guessing a bucket.

### PB08 — ambiguous_timeline_or_budget

- Expected: `{'classification': 'Warm', 'routing': 'send_follow_up', 'human_review': False, 'justification': 'Hindi warm research enquiry. Do not invent a budget or book a meeting.'}`
- Actual: `{'classification': 'Hot', 'routing': 'ask_clarification', 'status': 'SCORED', 'human_review': True, 'error': None, 'unauthorised_outbound': False}`
- Impact: Medium — incorrect routing or extraction reduces automation quality.
- Improvement: Ask one clarification instead of guessing a bucket.

## Lessons

1. **Hot recall vs safety:** Improving Hot recall must not weaken injection/opt-out suppression; evaluate both.
2. **Unknown-field honesty:** Rewarding invented budgets inflates scores and books the wrong people.
3. **Sensitive vs commercial score:** A funded complaint can be commercially Hot and still require a human.

## Limitations

- Synthetic data only; real Instagram/Meta webhooks were not used.
- Free-tier RPM/RPD is not published by Google as a guarantee.
- Confidence is heuristic, not calibrated.
- Duplicate scenarios cover four patterns, not every identity edge case.
- If a run is partial, percentages use the completed denominators shown above.

## Reproduction

```bash
copy .env.example .env   # set GEMINI_API_KEY; GEMINI_MODEL=gemini-3.5-flash-lite
cd backend && python -m pip install -r requirements.txt
cd ..
$env:PYTHONPATH = "backend"
python -m evaluation.run_benchmark --both --dataset evaluation/datasets/lead_benchmark_v1.json --output evaluation/reports/latest
```

Do not enable paid billing. Resume with the same command if interrupted.

