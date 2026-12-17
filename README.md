# LeadPilot AI

**Agentic Lead Qualification & Automation CRM** — take-home assignment for the AI Engineer (AI Workflows) role at **Prewise Digital**.

**Current phase: Phase 3** — persistent CRM, deterministic scoring, cross-channel deduplication, webhook idempotency, status machine, audit/error/human-review queues. Phases 1–2 remain intact.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS, ShadCN UI |
| Backend | Python, FastAPI |
| Agents | LangGraph (CRM qualification workflow) |
| LLM | Google Gemini via Google Gen AI SDK (**free tier**, `gemini-3.5-flash-lite`) |
| Database | SQLite + SQLAlchemy (persistent file) |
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

If upgrading from Phase 1/2, delete the old `leadpilot.db` once so Phase 3 tables initialise cleanly (`scripts/init_db.py`).

## Phase 3 CRM workflow

```text
Capture → Normalise → Idempotency Check → Identity Resolution
       → Guardrails → Qualification → Deterministic Scoring
       → Routing Decision (prepared) → Audit
```

Leads are **persisted before Gemini** so failed qualification remains recoverable. Phase 4 will execute follow-ups / meeting booking; Phase 3 only records routing decisions.

## Key APIs

| Method | Path |
|---|---|
| POST | `/api/webhooks/instagram`, `/api/webhooks/website` |
| GET | `/api/leads`, `/api/leads/{id}`, `.../activities`, `.../scores`, `.../messages` |
| PATCH | `/api/leads/{id}/status`, `/api/leads/{id}/owner` |
| POST | `/api/leads/{id}/rescore`, `/api/leads/{id}/opt-out` |
| GET | `/api/crm/stats`, `/api/reviews`, `/api/errors`, `/api/audit-logs` |
| POST | `/api/reviews/{id}/resolve`, `/api/errors/{id}/retry` |

## Scoring

See [`docs/scoring_rubric.md`](docs/scoring_rubric.md). Hot ≥75, Warm 40–74, Cold ≤39. Automation confidence threshold **0.70** (heuristic). Low confidence → human review even if Hot.

## Deduplication assumption

Cross-channel merge requires a **reliable shared identifier** (normalised email, normalised phone, Instagram user id, or previously linked verified identity). Names/companies/similar messages alone never merge. Conflicts open a human-review item.

## Testing

```bash
cd backend
pytest -m "not integration" -q
pytest -m integration -s   # few real Gemini calls only
```

## Docs

- [`docs/requirements.md`](docs/requirements.md) — requirements map  
- [`docs/architecture.md`](docs/architecture.md) — workflow + schema  
- [`docs/scoring_rubric.md`](docs/scoring_rubric.md) — scoring  
- [`prompts/README.md`](prompts/README.md) — prompt pack  

## AI coding assistant disclosure

Built with assistance from **Cursor**. Human review owns architecture decisions, rubric design, evaluation honesty, and walkthrough explanations.

## Security / hygiene

- `.env` and `*.db` gitignored  
- Assignment DOCX gitignored (do not publish without permission)  
- Audit logs PII-masked  
- Synthetic data only  
