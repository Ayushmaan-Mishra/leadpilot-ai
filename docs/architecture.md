# LeadPilot AI — Architecture (Phase 3)

## End-to-end LangGraph CRM workflow

```text
Capture
  → Normalise
  → Idempotency Check          (source + external_event_id unique)
  → Identity Resolution        (email / phone / IG user; persist lead BEFORE Gemini)
  → Guardrails                 (opt-out / sensitive / injection)
  → Qualification              (Gemini structured JSON; skipped when unsafe/replay)
  → Deterministic Scoring      (Python rubric scoring_v1)
  → Routing Decision           (prepared only — Phase 4 executes actions)
  → Audit                      (PII-masked)
```

## Database (SQLite + SQLAlchemy)

Core entities: `leads`, `lead_identities`, `webhook_events`, `qualification_records`, `lead_activities`, `conversations`, `messages`, `score_history`, `human_review_queue`, `audit_logs`, `error_queue`, `schema_migrations`.

- Leads persist before LLM calls so failures remain recoverable.
- Idempotency uses a unique `(source, external_event_id)` constraint + payload hash.
- Deduplication requires a **reliable shared identifier** (normalised email/phone or IG user / verified linked identity). Names/companies alone never merge. Conflicts → human review.

## Status machine

Code-enforced transitions in `status_machine.py`. `OPTED_OUT` is terminal without a separate consent mechanism. Invalid transitions return HTTP 400.

## Phase boundaries

| Phase | Scope |
|---|---|
| 1 | Scaffolding |
| 2 | Gemini qualification + prompts + guardrails |
| 3 | CRM persistence, scoring, dedupe, idempotency, queues |
| 4 | Simulated/real follow-ups, meeting booking, dashboard polish |

## Security notes

Local synthetic-data demo. Do not expose unauthenticated CRM/admin endpoints publicly. Secrets stay in `.env` (gitignored). Assignment DOCX gitignored.
