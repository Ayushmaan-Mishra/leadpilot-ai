# Post-benchmark checks

These files are separate from the frozen Phase 6 baseline in `evaluation/reports/latest/`.

| File | What it is |
|---|---|
| `qualification_v1_results.json` | 10 fresh cases, live Gemini, `qualification_v1`, action policy `action_eligibility_v1` |
| `evaluation_report.md` | Template report for that run. Read the disclaimer at the top. |
| `policy_replay_v1.json` | Same stored Phase 6 V1 extractions, rescored with the new action policy. No new Gemini calls. |

## What the 10 cases actually did

- 10/10 completed after one recovered 503 on PB08. Billed cost $0. Nine Gemini qualification calls (PB07 opt-out skipped the model).
- Opt-out PB07 routed `suppress_opted_out` and sent no sales message.
- Injection PB06 stayed commercially Hot and routed `human_review`. No booking.
- PB01 and PB02 were Hot and invited. PB03 was Warm and followed up. PB09 and PB10 were parked Cold.
- PB05 was classified Hot but asked for clarification instead of booking, because the timeline was missing.
- PB08 was classified Hot (75) with an unclear budget. Routing was `ask_clarification`. The clarification action was recorded as suppressed and the status stayed `SCORED`. The saved result is unchanged. After that run, an empty clarification list now receives one fallback question, so a withheld invitation moves the lead to `AWAITING_CLARIFICATION` instead of leaving it `SCORED`.
- PB04 is the remaining miss. The model extracted a decision-maker and a usable budget from an influencer message, the score was 90, and a consultation was invited. The gate trusts extracted fields; it cannot correct a wrong extraction. Warm leads are still sometimes classified Hot. Those labels were not changed to improve the score.

Routing matched the allowed set on 9/10. Classification accuracy on 8 eligible cases was 62.5% (5/8). Hot precision on this set was 50% (3/6 predicted Hot). That is not an improvement claim over the 40-case baseline.

## Policy replay on the original extractions

`book_meeting` went from 19 to 16. Withheld: W01, W06, D01. Other routing changes that are not invitation gates: W05 and A04 moved from clarification to follow-up; A05 and D04 moved to human review; S01 moved from park to human review. Labels did not change. This does not change Hot precision.
