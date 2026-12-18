# LeadPilot AI

**Agentic Lead Qualification & Automation CRM** — take-home assignment for the AI Engineer (AI Workflows) role at **Prewise Digital**.

**Current phase: Phase 6** — evaluation harness, frozen 40-case benchmark, V1 vs V2 prompt comparison, and dashboard Evaluation page. Phases 1–5 remain intact. Phase 7 (final docs / PRD / submission) is not started.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS, ShadCN UI, Recharts, Lucide |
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
copy .env.example .env.local   # or set NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm install
npm run dev
```

- Dashboard: http://localhost:3000  
- API docs: http://127.0.0.1:8000/docs  

**Note:** Local synthetic-data demo. Do not expose unauthenticated CRM/admin endpoints publicly.

## Dashboard (Phase 5)

Sidebar routes (all wired to real APIs):

| Page | Purpose |
|---|---|
| Overview | Live KPIs + charts from `/api/crm/stats` |
| All Leads | Searchable CRM table |
| Lead detail | Score rubric, actions, conversation, bookings |
| Pipeline | Kanban by status (backend-enforced transitions) |
| Conversations | Inbox + synthetic reply simulator |
| Bookings | Simulated consultations (no Meet URLs) |
| Lead Simulator | Website/Instagram webhook presets |
| Workflows | LangGraph map + audit execution list |
| Human Review | Accept / resolve / feedback |
| Error Queue | Retry + process-pending |
| Evaluation | Frozen `lead_benchmark_v1` metrics from `/api/evaluation/latest` |
| Audit Logs | Sanitised event log |
| Settings | Read-only public config (no secrets) |

### Demo tips

1. Open **Lead Simulator** → use presets (Hot / Warm / Cold / injection / opt-out / duplicate).  
2. Keep **Qualify (Gemini)** on only when needed — it consumes free quota.  
3. Follow the created lead into **Conversations** / **Bookings** / **Human Review**.  
4. Instagram, messaging and calendar are **simulated** — banners say so throughout the UI.

### Screenshot

See [`docs/screenshots/phase5-simulator.png`](docs/screenshots/phase5-simulator.png).

## Simulated vs real

| Feature | Reality |
|---|---|
| Qualification / NLU | Real Gemini (free tier) |
| Outbound messages | **Simulated** |
| Calendar / bookings | **Simulated** — `join_link` always null |
| Dashboard data | **Real** SQLite / API — no fake KPIs |
| Paid messaging | Not enabled |

## Evaluation (Phase 6)

Frozen labelled set: [`evaluation/datasets/lead_benchmark_v1.json`](evaluation/datasets/lead_benchmark_v1.json) (40 synthetic cases). Ground truth was written **before** either prompt was scored.

```powershell
$env:PYTHONPATH = "backend"
python -m evaluation.run_benchmark --both
```

Requires `GEMINI_API_KEY` and `GEMINI_MODEL=gemini-3.5-flash-lite`. Uses isolated SQLite files under `evaluation/reports/latest/`; does **not** reset `leadpilot.db`. Interrupted runs resume. Do not enable paid billing. Full instructions: [`evaluation/README.md`](evaluation/README.md).

## Testing

```bash
cd backend
pytest -m "not integration" -q
pytest -m integration -s

cd ../frontend
npm run lint
npm run build
```

## Docs

- [`docs/requirements.md`](docs/requirements.md)  
- [`docs/architecture.md`](docs/architecture.md)  
- [`docs/scoring_rubric.md`](docs/scoring_rubric.md)  
- [`prompts/messages/README.md`](prompts/messages/README.md)  

## AI coding assistant disclosure

Built with assistance from **Cursor**. Human review owns architecture, rubric design, evaluation honesty, and walkthrough explanations.

## Known limitations

- No real Google Calendar / Meet / WhatsApp / Instagram send  
- Exactly-once delivery is not claimed for future real providers  
- Free Gemini quota / unpublished RPM-RPD can make a run partial — resume the same command  
- Confidence is a heuristic, not a calibrated probability  

## Security / hygiene

- `.env`, `frontend/.env.local`, and `*.db` gitignored  
- Assignment DOCX gitignored  
- API keys never returned to the frontend  
