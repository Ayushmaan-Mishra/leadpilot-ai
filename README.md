# LeadPilot AI

**Agentic Lead Qualification & Automation CRM** — take-home assignment for the AI Engineer (AI Workflows) role at **Prewise Digital**.

**Current phase: Phase 4** — automated actions, simulated outbound messaging, Hot consultation booking, Warm follow-up, Cold park/nurture, clarification lifecycle, rate limits, action outbox, human handover/feedback. Phases 1–3 remain intact. Phase 5 (full CRM dashboard) is not started.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS, ShadCN UI |
| Backend | Python, FastAPI |
| Agents | LangGraph (CRM qualification + action routing) |
| LLM | Google Gemini via Google Gen AI SDK (**free tier**, `gemini-3.5-flash-lite`) |
| Database | SQLite + SQLAlchemy (persistent file; safe additive migrations) |
| Validation | Pydantic |
| Testing | Pytest |
| Containers | Docker Compose |

## Quick start

```bash
copy .env.example .env
# set GEMINI_API_KEY; GEMINI_MODEL=gemini-3.5-flash-lite

cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python ..\scripts\init_db.py
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

- API docs: http://127.0.0.1:8000/docs  
- Frontend: http://127.0.0.1:3000  

**Note:** This is a **local synthetic-data demo**. Do not expose unauthenticated CRM/admin endpoints publicly.

Upgrading from Phase 3: start the app once — `phase4_v1` runs an additive migration with SQLite backup. **Do not delete** `leadpilot.db` to “fix” schema changes.

## Phase 4 CRM workflow

```text
Capture → Normalise → Idempotency → Identity Resolution → Guardrails
       → Qualification (Gemini) → Deterministic Scoring → Routing Decision
       → Action Execution (Python outbox) → Audit
```

Gemini proposes structured qualification only. **Python** decides routing and executes (or suppresses) outbound actions.

### Simulated vs real

| Feature | Reality |
|---|---|
| Qualification / NLU | Real Gemini (free tier) |
| Outbound messages | **Simulated** — persisted, labelled, delivery IDs |
| Calendar / bookings | **Simulated** Asia/Kolkata slots; no fabricated Meet URLs |
| Paid SMS / WhatsApp / IG send | Not enabled |

### Message limits (persistent)

- Max **3** automated outreach messages / lead / rolling 24h  
- Max **1** unsolicited Warm follow-up / 24h  
- Max **5** transactional booking replies / 24h (so slot offers/confirmations are not blocked after the customer engages)  
- Opt-out and sensitive-case restrictions override both  

### Booking assumptions

- Default consultation **30 minutes**, timezone **Asia/Kolkata**  
- Hot → invitation only; booking requires explicit acceptance + slot selection  
- `join_link` is always `null`; meeting label clearly says simulated  

## Key APIs

| Method | Path |
|---|---|
| POST | `/api/webhooks/instagram`, `/api/webhooks/website` |
| GET | `/api/leads`, `/api/leads/{id}`, `.../activities`, `.../scores`, `.../messages` |
| PATCH | `/api/leads/{id}/status`, `/api/leads/{id}/owner` |
| POST | `/api/leads/{id}/rescore`, `/api/leads/{id}/opt-out` |
| POST | `/api/leads/{id}/reply`, `/api/leads/{id}/execute-action`, `/api/leads/{id}/feedback` |
| GET | `/api/leads/{id}/conversation`, `/api/leads/{id}/actions` |
| GET/POST | `/api/actions`, `/api/actions/{id}/retry`, `/api/actions/process-pending` |
| GET | `/api/calendar/availability`, `/api/bookings`, `/api/bookings/{id}` |
| POST | `/api/bookings/{id}/cancel`, `/api/bookings/{id}/reschedule` |
| GET/POST | `/api/reviews`, `/api/reviews/{id}/accept`, `/api/reviews/{id}/resolve` |
| GET | `/api/crm/stats`, `/api/errors`, `/api/audit-logs` |
| POST | `/api/demo/process-expired-clarifications` |

## Scoring

See [`docs/scoring_rubric.md`](docs/scoring_rubric.md). Hot ≥75, Warm 40–74, Cold ≤39. Automation confidence threshold **0.70**. Cold parks by default; clarification is for Hot/Warm gaps.

## Deduplication assumption

Cross-channel merge requires a **reliable shared identifier** (normalised email, normalised phone, Instagram user id, or previously linked verified identity). Names/companies/similar messages alone never merge. Conflicts open a human-review item.

## Testing

```bash
cd backend
pytest -m "not integration" -q
pytest -m integration -s   # few real Gemini calls only
python ..\scripts\phase4_live_verify.py   # against running uvicorn
```

## Docs

- [`docs/requirements.md`](docs/requirements.md) — requirements map  
- [`docs/architecture.md`](docs/architecture.md) — workflow + schema  
- [`docs/scoring_rubric.md`](docs/scoring_rubric.md) — scoring  
- [`prompts/README.md`](prompts/README.md) — prompt pack  
- [`prompts/messages/README.md`](prompts/messages/README.md) — outbound templates  

## AI coding assistant disclosure

Built with assistance from **Cursor**. Human review owns architecture decisions, rubric design, evaluation honesty, and walkthrough explanations.

## Security / hygiene

- `.env` and `*.db` gitignored  
- Assignment DOCX gitignored (do not publish without permission)  
- Audit logs PII-masked  
- Synthetic data only  

## Known limitations

- No real Google Calendar / Meet / WhatsApp / Instagram send  
- Exactly-once delivery is **not** claimed for future real providers unless the provider supports idempotency  
- Full evaluation harness and CRM dashboard UI deferred to Phase 5  
- Free Gemini quota is preserved by mocking in unit/E2E tests  
