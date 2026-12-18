# Phase 6 metric audit

Checked against the frozen files. Predictions and ground-truth labels were not edited.

## Classification

V1 confusion, rows true Hot/Warm/Cold, columns predicted the same:

`[[11, 1, 0], [9, 3, 1], [0, 1, 7]]`

Correct = 11 + 3 + 7 = **21**. Eligible = 12 + 13 + 8 = **33**. Accuracy = 21/33 = **0.63636**. Matches the report.

Hot precision = 11 / (11 + 9 + 0) = **0.55**. Hot recall = 11/12 = **0.9167**. Hot F1 = 2 * 0.55 * 0.9167 / (0.55 + 0.9167) = **0.6875**. Support matches 12, 13, 8. Abstentions = 0, so coverage is 33/33 and end-to-end accuracy equals accuracy among classified cases.

V2 matrix `[[11, 1, 0], [9, 2, 2], [0, 0, 8]]` is also 21/33.

## Extraction, schema, evidence

Known-field 402/477 and unknown-field 146/163 are the denominators printed in the report. They count field checks, not leads.

Schema success **90% is 36/40 cases**, including four cases that skip Gemini (sensitive or opt-out) and therefore have no schema to validate. Among cases that called Gemini, schema success is higher. The 90% figure should not be read as “10% of model JSON failed validation.”

Evidence validity **100%** means a non-empty quote string was present. It does not mean the quote was verified against the source message.

## Routing and dedup

Routing 30/40 uses every case, including non-scorable ones. Opt-out routing was **0/2** because the stored decision was `human_review` while status was `OPTED_OUT` and no sales message was sent. That baseline result is unchanged. The code fix is later and is not merged into these 30/40.

Dedup “correct” counts confirmed meetings against `expected_bookings_max`, not invitation rows. Identity resolution was 4/4. V1 D04 failed the message cap (3 outbound vs max 2).

## Tokens, calls, cost

V1 tokens 19,695 in and 16,159 out. Hypothetical paid price at $0.30/M input and $2.50/M output:

`(19695/1e6)*0.30 + (16159/1e6)*2.50 = 0.046306`

V2: `(29289/1e6)*0.30 + (20208/1e6)*2.50 = 0.059307`

Source: Gemini API pricing page for Gemini 3.5 Flash-Lite, retrieved 2026-12-18. **Billed amount is $0** because the run stayed on the free tier. The dollar figures are hypothetical.

Workflow Gemini calls were **39 + 39**. Opt-out and sensitive cases skip the model, which is why the mean is below 1. The case-level `retry_count` is 0. The runner log recorded one V2 **503** that the provider retried internally. That retry is not in the case counter. Two quota pings (`PONG`) were extra and are not inside the 78.
