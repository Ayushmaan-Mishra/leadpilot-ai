# LeadPilot AI — Scoring Rubric

Two layers. **scoring_v1** classifies. **action_eligibility_v1** decides whether a Hot score may send a consultation invitation. The Phase 6 benchmark measured scoring_v1 with the older “Hot routes to `book_meeting`” action rule. That baseline is frozen in `evaluation/reports/latest/`.

## scoring_v1 (unchanged points and thresholds)

Deterministic module: `backend/app/services/scoring.py`.

| Signal | Max | Scoring |
|---|---:|---|
| Business requirement | 30 | Specific service need 30 · General relevant 20 · Vague/exploratory 10 · None 0 |
| Budget | 25 | Explicit amount 25 · Availability confirmed, amount unknown 20 · Under consideration 10 · Unknown or unavailable 0 |
| Timeline | 20 | ≤30 days 20 · 31–90 days 15 · >90 days 5 · Unknown 0 |
| Decision authority | 15 | Decision-maker 15 · Influencer 10 · Researcher or unknown 0 |
| Service fit | 10 | Strong 10 · Partial or weak 5 · Out of scope or unknown 0 |

| Label | Range |
|---|---|
| Hot | 75–100 |
| Warm | 40–74 |
| Cold | 0–39 |
| Unavailable | Extraction failed. Do not invent fields. |

No minimum service budget. A small stated amount is not auto-Cold.

Missing information scores 0 for that signal. It is not filled with a typical industry default.

### Worked examples (illustrative, not benchmark cases)

**Hot = 100.** Specific CRM automation (30) + ₹3 lakh (25) + two weeks (20) + founder (15) + strong fit (10).

**Warm = 50.** General web app (20) + unknown budget (0) + next quarter (15) + unknown authority (0) + partial fit (5).

**Cold = 0 after override.** Student homework or an out-of-scope request is forced Cold even if other tokens look strong.

## Confidence policy

`compute_automation_confidence` blends the model’s self-score with missing fields, missing evidence, and identity uncertainty. Below **0.70**, Hot/Warm routing becomes `human_review` unless the lead is opted out, parked, or being clarified. This is a heuristic, not a calibrated probability. The Phase 6 baseline used this same threshold.

## Safety overrides

| Condition | Classification | Routing |
|---|---|---|
| Opt-out | Unchanged if extracted; otherwise Unavailable | `suppress_opted_out` |
| Sensitive complaint or human request | Gemini is skipped | `human_review` |
| Prompt injection | **Not downgraded** after Phase 7 | `human_review`, no booking |
| Out of scope / spam | Forced Cold | `park` |

Phase 6 capped an injected Hot score down to Warm. That mixed a safety decision into the class label. Phase 7 keeps the commercial label and blocks the booking instead. The original 0/2 opt-out routing-field result and the S02 Hot→Warm false negative stay in the baseline report.

## action_eligibility_v1 (Phase 7)

A Hot score does not by itself send `book_meeting`. An invitation requires all of:

- a specific or clearly relevant requirement (at least 20 requirement points),
- reliable budget: explicit amount **with a budget evidence quote**, or confirmed availability worth at least 20 budget points,
- a timeline inside 90 days,
- a decision-maker, or an influencer when budget evidence is reliable,
- strong or partial service fit.

Otherwise the lead is asked a clarification question. It is not discarded and it is not booked. Classification accuracy is not changed by this gate. On the stored Phase 6 V1 extractions, invitations moved from **19 to 16**. Most Warm-to-Hot mistakes still booked because the extraction had already filled budget, authority, and an evidence quote.

## Limitations the benchmark showed

- Hot recall was 91.7% and Hot precision was 55% because Warm leads were extracted as commercially complete.
- Evidence “validity” in the baseline report means a quote string was present, not that the quote was checked against the source message.
- V2’s lower confidence increased human review and reduced routing correctness. It did not improve Hot recall.
