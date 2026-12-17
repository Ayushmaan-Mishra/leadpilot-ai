# LeadPilot AI — Backend (Phase 3)

FastAPI + SQLAlchemy + LangGraph + Gemini.

## Run

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python ..\scripts\init_db.py
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Tests

```bash
pytest -m "not integration" -q
pytest -m integration -s
```

## Layout

- `app/models/crm.py` — CRM schema
- `app/agents/crm_workflow.py` — persistent LangGraph pipeline
- `app/agents/workflow.py` — Phase 2 qualification graph (preserved)
- `app/services/scoring.py` — deterministic rubric
- `app/services/identity.py` — dedupe helpers
- `app/services/status_machine.py` — transitions
- `app/api/crm.py` — CRM REST API
- `app/api/webhooks.py` — idempotent webhooks
