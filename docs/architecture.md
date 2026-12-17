# LeadPilot AI — Architecture (Phase 5)

## End-to-end LangGraph CRM workflow

```text
Capture
  → Normalise
  → Idempotency Check
  → Identity Resolution
  → Guardrails
  → Qualification              (Gemini structured JSON)
  → Deterministic Scoring      (Python scoring_v1)
  → Routing Decision           (Python)
  → Action Execution           (outbox + eligibility + rate limits)
  → Audit
```

Gemini never executes side effects. The Phase 5 dashboard visualises this graph on **Workflows** and inspects real audit rows.

## Frontend (Phase 5)

Next.js App Router dashboard under `frontend/src/app/(dashboard)/*`.

- Typed client: `frontend/src/lib/api.ts` → `NEXT_PUBLIC_API_BASE_URL`
- No secrets in the browser; settings come from `GET /api/settings/public`
- All operational numbers come from SQLite via FastAPI (no hardcoded KPIs)

## Backend additions for the dashboard

| Endpoint | Purpose |
|---|---|
| `GET /api/crm/stats` | Expanded KPIs, funnel, charts, recent leads/activity |
| `GET /api/settings/public` | Non-secret configuration |
| `GET /api/conversations` | Inbox list for Conversations page |

Phase 1–4 APIs (webhooks, leads, actions, bookings, reviews, errors, audit) unchanged in behaviour.

## Simulated vs real

| Capability | Status |
|---|---|
| Gemini qualification | Real (free tier) |
| Outbound DMs / email / WhatsApp | Simulated |
| Calendar / Meet / Teams | Simulated — no join URLs |
| Dashboard metrics | Real DB |

## Phase boundaries

| Phase | Scope |
|---|---|
| 1–3 | Scaffolding, qualification, CRM persistence |
| 4 | Actions, booking, outbound reliability |
| 5 | CRM dashboard UI |
| 6 | Evaluation harness (not started) |
