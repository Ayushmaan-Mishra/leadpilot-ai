# LeadPilot AI — Architecture (Phase 4)

## End-to-end LangGraph CRM workflow

```text
Capture
  → Normalise
  → Idempotency Check          (source + external_event_id unique)
  → Identity Resolution        (email / phone / IG user; persist lead BEFORE Gemini)
  → Guardrails                 (opt-out / sensitive / injection)
  → Qualification              (Gemini structured JSON; skipped when unsafe/replay)
  → Deterministic Scoring      (Python rubric scoring_v1)
  → Routing Decision           (Python — Gemini never executes side effects)
  → Action Execution           (Phase 4 outbox + eligibility + rate limits)
  → Audit                      (PII-masked)
```

**Action types:** `book_meeting`, `send_follow_up`, `ask_clarification`, `nurture`, `park`, `human_review`, `suppress_communication` (+ internal slot/booking helpers).

## Phase 4 subsystems

| Subsystem | Role |
|---|---|
| Outbound action outbox | Idempotent queue (`pending` → `processing` → `completed` / `failed` / `suppressed`) with bounded retries + exponential backoff |
| Simulated messaging | Provider interface; persists messages; returns simulated delivery IDs; never claims real IG/email/WhatsApp send |
| Message templates | Versioned pack `messages_v1` (EN/HI/Hinglish where feasible); omit unknown fields; no invented prices/availability |
| Simulated calendar | Asia/Kolkata business hours; 30-minute slots; conflict/double-book prevention; no fabricated Meet URLs |
| Consultation booking | Multi-turn: invite → accept → offer slots → select → confirm; explicit acceptance required |
| Warm follow-up | Personalised template; merge replies; requalify; Hot → booking workflow |
| Cold park / nurture | Default park; optional low-touch nurture only for partial/strong fit |
| Clarification lifecycle | Max 2 questions/cycle; 24h expiry; demo endpoint advances time without sleeps |
| Rate limits | Persistent counters: outreach 3/24h, warm unsolicited 1/24h, transactional 5/24h; opt-out/sensitive override both |
| Human handover | Review accept, assign owner, feedback records (no auto-retrain) |

## Database (SQLite + SQLAlchemy)

**Phase 3:** `leads`, `lead_identities`, `webhook_events`, `qualification_records`, `lead_activities`, `conversations`, `messages`, `score_history`, `human_review_queue`, `audit_logs`, `error_queue`, `schema_migrations`.

**Phase 4 additions (`phase4_v1`):** `outbound_actions`, `calendar_slots`, `bookings`, `lead_conversation_states`, `lead_message_counters`, `feedback_records`, `customer_reply_events`.

Safe additive migration with SQLite backup — **do not delete** existing DB to upgrade. Schema version tracked in `schema_migrations`.

Constraints: unique action `idempotency_key`; unique booking `booking_reference` / confirmation key; unique slot start+timezone; reply event idempotency.

## Status machine

Code-enforced transitions. Notable Phase 4 statuses: `AWAITING_CLARIFICATION`, `BOOKING_PENDING`, `MEETING_BOOKED`, `FOLLOW_UP_SENT`, `PARKED`, `HANDED_OVER`, `OPTED_OUT` (terminal without separate consent).

## Simulated vs real

| Capability | Status |
|---|---|
| Gemini qualification | Real (free tier `gemini-3.5-flash-lite`) |
| Outbound DMs / email / WhatsApp | **Simulated only** |
| Calendar / Meet / Teams | **Simulated** — labelled booking record, `join_link` always `null` |
| Google Calendar OAuth | Deferred / optional later |
| Paid messaging APIs | Not enabled |

## Security notes

Local synthetic-data demo. Do not expose unauthenticated CRM/admin endpoints publicly. Secrets stay in `.env` (gitignored). Assignment DOCX gitignored.

## Phase boundaries

| Phase | Scope |
|---|---|
| 1 | Scaffolding |
| 2 | Gemini qualification + prompts + guardrails |
| 3 | CRM persistence, scoring, dedupe, idempotency, queues |
| 4 | Automated actions, simulated outbound, booking, rate limits, handover |
| 5 | Complete CRM dashboard (not started) |
