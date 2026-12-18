# AI coding assistance

ChatGPT and Cursor were used while building LeadPilot AI. They helped with planning, architecture sketches, implementation, debugging, tests, evaluation code, and documentation.

That includes the FastAPI and LangGraph workflow, the Next.js dashboard, the scoring module, the evaluation harness, and the Phase 6 benchmark runner. I reviewed the routing rules, the decision to keep Gemini away from side effects, the Hot/Warm/Cold thresholds, and the choice not to change frozen labels after seeing model output.

I do not claim that every line was typed without assistance. For the interview I need to be able to open the files below and explain them without reading from a generated summary:

- `backend/app/agents/crm_workflow.py` — `run_crm_workflow`
- `backend/app/services/scoring.py` — `score_lead`, `hot_invite_eligible`
- `backend/app/services/actions.py` — booking and outbound execution
- `backend/app/services/rate_limits.py` — `check_and_consume`, `release_consumption`
- `evaluation/run_benchmark.py` and `evaluation/reports/latest/evaluation_report.md`

The benchmark numbers in that report are from live `gemini-3.5-flash-lite` calls, not from a mock substituted afterwards.
