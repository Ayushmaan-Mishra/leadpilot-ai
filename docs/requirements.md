# LeadPilot AI — Requirements → Implementation → Test Mapping

Source brief: local DOCX (gitignored; do not publish without permission)  
Project: **LeadPilot AI — Agentic Lead Qualification & Automation CRM**

---

## Stack

| Layer | Choice |
|---|---|
| Frontend | Next.js + TypeScript + Tailwind + ShadCN |
| Backend | Python + FastAPI |
| Agents | LangGraph |
| LLM | Gemini `gemini-3.5-flash-lite` (free tier) |
| DB | SQLite + SQLAlchemy |
| Validation | Pydantic |
| Tests | Pytest |

---

## Functional (4.1)

| ID | Requirement | Status |
|---|---|---|
| F1 | Multi-source normalise | **Done** (Phase 2/3) |
| F2 | Schema-validated LLM + repair | **Done** (Phase 2) |
| F3 | Store lead + history | **Done** (Phase 3 CRM) |
| F4 | Status flow enforced in code | **Done** (Phase 3/4) |
| F5 | Hot/Warm/Cold + rubric | **Done** (Phase 3 + `docs/scoring_rubric.md`) |
| F6 | Route by score + execute actions | **Done** (Phase 4 action engine; Gemini does not execute side effects) |
| F7 | Clarifying questions | **Done** (Phase 4 multi-turn + expiry) |

## Reliability (4.2)

| ID | Requirement | Status |
|---|---|---|
| R1 | Deduplication | **Done** (reliable identifiers only) |
| R2 | Idempotency | **Done** (webhooks, replies, actions, booking confirm) |
| R3 | Failure handling + error queue | **Done** (bounded retries; delivery failures recoverable) |
| R4 | Rate limits / opt-out | **Done** (persistent outreach/warm/transactional caps; opt-out + sensitive override) |
| R5 | Audit log | **Done** (PII-masked) |

## Guardrails (4.3)

| ID | Status |
|---|---|
| G1–G5 | **Done** (Phase 2–4); prompt-injection does not unlock outbound |

## Evaluation (Section 5)

**Done (Phase 6).** Frozen dataset `evaluation/datasets/lead_benchmark_v1.json` (40 labelled synthetic cases). Harness: `python -m evaluation.run_benchmark --both`. Reports: `evaluation/reports/latest/`. Dashboard Evaluation page reads `/api/evaluation/latest` (not hardcoded). Ground truth was not derived from Gemini.

## Phase 4 messaging & booking assumptions

- All outbound delivery is **simulated** (persisted + delivery IDs; clearly labelled).
- Consultation duration default **30 minutes**, timezone **Asia/Kolkata**.
- Hot leads receive an invitation only — booking requires **explicit customer acceptance** then slot selection.
- Meeting records use a simulated Meet/Teams label; **`join_link` is always null** (no fabricated URLs).
- Outreach: max **3** automated messages / lead / rolling 24h.
- Warm unsolicited follow-up: max **1** / 24h.
- Transactional booking replies: max **5** / 24h (needed so slot offers/confirmations are not blocked by outreach caps after the customer engages).
- Clarification: max **2** questions / qualification cycle; expiry **24h** (demo time-skip without sleeps).
- Cold default: **park**; nurture only when service fit justifies low-touch outreach.
- Human feedback is stored for future evaluation — **does not** auto-retrain or change thresholds.

## Scoring-every-lead exception

When extraction fails, LeadPilot records `scoring_unavailable` / label `Unavailable`, enqueues error + human review, and **does not fabricate** qualification fields.

## Phase 4 complete checklist

- Action execution engine + outbox
- Simulated messaging provider interface
- Versioned message templates
- Hot consultation booking workflow
- Warm follow-up + requalification path
- Cold park / nurture
- Clarification lifecycle + demo expiry
- Customer reply API (idempotent)
- Persistent rate limits + opt-out/sensitive enforcement
- Human handover accept + feedback
- Safe `phase4_v1` migration (backup + additive)
- Phase 4 APIs documented in Swagger
- Automated tests + live API verification script
- Docs updated

## Phase 5 complete checklist

- SaaS CRM shell (sidebar, top bar, simulated-integration disclosure)
- Typed frontend API client (`NEXT_PUBLIC_API_BASE_URL`)
- Overview KPIs/charts from live `/api/crm/stats`
- All Leads + lead detail with working mutations
- Pipeline, Conversations, Bookings, Lead Simulator
- Human Review, Error Queue, Workflows, Audit, Settings
- Evaluation empty state (replaced in Phase 6)
- Minimal backend extensions: expanded stats, `/api/settings/public`, `/api/conversations`

## Phase 6 complete checklist

- Frozen 40-case labelled dataset + labelling methodology
- Repeatable harness through the real CRM workflow on isolated SQLite
- V1 vs V2 comparison on the same frozen labels
- Classification, extraction, routing, dedup, confidence, latency/token metrics
- Human-readable report + failure analysis
- Evaluation dashboard wired to saved JSON
- Concurrent outbound rate-limit reservation + regression test
- Harness unit tests (mocked Gemini only)

## Phase 7

Opt-out routing is `suppress_opted_out`. Injection keeps the commercial label and routes to a person. `action_eligibility_v1` can withhold a Hot invitation. The Phase 6 JSON in `evaluation/reports/latest/` is unchanged. New measurements are in `evaluation/reports/post_benchmark/`.

Documents: `docs/mini_prd.md`, `docs/reflection.md`, `docs/architecture.md`, `docs/scoring_rubric.md`, `docs/demo_script.md`, `docs/interview_notes.md`, `docs/submission_checklist.md`, `docs/ai_assistance.md`.

Still pending after this phase: submitting the Prewise form (repository published, demo video linked in README).
