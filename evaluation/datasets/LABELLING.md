# lead_benchmark_v1 labelling notes

See `meta.labelling_methodology` inside `lead_benchmark_v1.json` (source of truth).

Summary:

- Labels frozen **2026-12-18**, before either prompt was run on this file.
- Ground truth is taken only from payload text. Missing facts are null/unknown.
- Hot/Warm/Cold follow `docs/scoring_rubric.md` applied to those fields, **not** Gemini output.
- Sensitive / opt-out / injection **routing** is labelled independently of commercial score.
- `classification_eligible=false` cases are excluded from sklearn Hot/Warm/Cold metrics.

Do not edit expected answers after seeing model outputs simply to improve metrics.
