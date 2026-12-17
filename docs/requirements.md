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
| F4 | Status flow enforced in code | **Done** (Phase 3) |
| F5 | Hot/Warm/Cold + rubric | **Done** (Phase 3 + `docs/scoring_rubric.md`) |
| F6 | Route by score | **Partial** — routing decisions persisted; execution in Phase 4 |
| F7 | Clarifying questions | **Done** (Phase 2/3) |

## Reliability (4.2)

| ID | Requirement | Status |
|---|---|---|
| R1 | Deduplication | **Done** (reliable identifiers only) |
| R2 | Idempotency | **Done** (DB unique key + payload hash) |
| R3 | Failure handling + error queue | **Done** (bounded retries; rate-limit not looped) |
| R4 | Rate limits / opt-out | **Partial** — opt-out enforced; outbound caps in Phase 4 |
| R5 | Audit log | **Done** (PII-masked) |

## Guardrails (4.3)

| ID | Status |
|---|---|
| G1–G5 | **Done** (Phase 2/3) |

## Evaluation (Section 5)

Deferred to preserve free quota — Phase 4/eval.

## Phase 3 complete checklist

- Persistent CRM models + `scripts/init_db.py`
- Deduplication + identity normalisation
- Webhook idempotency with conflict handling
- Deterministic scoring + confidence policy
- Status machine
- Audit / error / human review queues
- Extended LangGraph CRM workflow
- CRM APIs
- Automated tests + limited real Gemini E2E
- Docs updated

## Scoring-every-lead exception

When extraction fails, LeadPilot records `scoring_unavailable` / label `Unavailable`, enqueues error + human review, and **does not fabricate** qualification fields. This is the documented exception to “score every lead” under LLM failure.

## Phase 4 remaining

Execute follow-ups / meeting booking (simulated), CRM dashboard UI, full evaluation harness (≥30 leads), demo video, PRD/reflection polish.
