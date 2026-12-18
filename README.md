# LeadPilot AI

A local CRM that qualifies Instagram and website enquiries for a small technology-services company. Gemini reads the message. A deterministic rubric scores it. The workflow then invites, follows up, clarifies, parks, suppresses, or hands the lead to a person.

This is a functional technical take-home and a local demonstration. Messaging, Instagram delivery, and calendar booking are simulated. It is not a production system.

![Overview](docs/screenshots/overview.png)

![Lead simulator](docs/screenshots/simulator.png)

![Lead scoring](docs/screenshots/lead-detail.png)

![Simulated booking](docs/screenshots/booking.png)

![Evaluation baseline](docs/screenshots/evaluation.png)

![Human review](docs/screenshots/human-review.png)

## Demo video

**Recorded walkthrough (about 4 minutes):** [Prewise demo on Google Drive](https://drive.google.com/file/d/1kP2bGduFcTVSJSCiUMAX14IdGmF7gT4Y/view?usp=sharing)

The video shows one Hot, one Warm, and one Cold lead end to end, an adversarial injection case, idempotent replay, and the frozen Phase 6 evaluation baseline. Instagram delivery, outbound messaging, and calendar booking in the recording are **simulated**; Gemini qualification and LangGraph orchestration are real. Narration outline: [docs/demo_script.md](docs/demo_script.md).

## Features

- Website form and simulated Instagram DM capture
- LangGraph workflow with idempotent webhooks and cross-channel identity matching
- Gemini 3.5 Flash-Lite structured extraction, schema validation, and bounded repair
- scoring_v1 (requirement 30, budget 25, timeline 20, authority 15, fit 10)
- action_eligibility_v1 so a Hot number alone does not send a consultation invite
- Opt-out suppression, prompt-injection handover, human review, and an error queue
- Simulated booking that confirms only after the customer accepts a slot
- Frozen 40-case V1/V2 benchmark and a separate 10-case regression

## Stack

| Layer | Choice |
|---|---|
| UI | Next.js, TypeScript, Tailwind, shadcn/ui |
| API | FastAPI |
| Workflow | LangGraph |
| Model | `gemini-3.5-flash-lite` on the Gemini free tier |
| Data | SQLite and SQLAlchemy |
| Checks | Pydantic, Pytest |

## Architecture

```mermaid
flowchart LR
  sim[Instagram and website simulator] --> api[FastAPI]
  api --> graph[LangGraph]
  graph --> gemini[Gemini qualification]
  graph --> db[SQLite CRM]
  graph --> policy[Scoring and action policy]
  policy --> out[Simulated messaging and calendar]
  db --> dash[Next.js dashboard]
```

Detail, booking sequence, and error handover: [docs/architecture.md](docs/architecture.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | API, workflow, scoring, actions, tests |
| `frontend/` | Dashboard |
| `prompts/` | `qualification_v1.md` and `qualification_v2.md` |
| `evaluation/` | Dataset, harness, baseline and post-benchmark reports |
| `docs/` | PRD, rubric, reflection, demo script, interview notes |
| `scripts/init_db.py` | Creates the SQLite schema |

## Prerequisites

- Python 3.12 (verified locally with 3.12.7; the Docker image uses 3.12)
- Node.js 22 or newer (verified locally with 23.5.0; the Docker image uses 22)
- A Gemini API key on the free tier. Do not enable paid billing.

## Local setup

```powershell
copy .env.example .env
# Put your key in GEMINI_API_KEY. Leave GEMINI_MODEL=gemini-3.5-flash-lite
# QUALIFICATION_PROMPT_VERSION=v1 is the demo default.

cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python ..\scripts\init_db.py
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
copy .env.example .env.local
npm install
npm run dev
```

- Dashboard: http://localhost:3000
- API: http://127.0.0.1:8000
- OpenAPI: http://127.0.0.1:8000/docs

`scripts/init_db.py` creates tables. Later additive changes run through `app/core/migrations.py` on startup. Do not delete `leadpilot.db` if you want to keep demo leads. The benchmark writes its own SQLite files under `evaluation/reports/` and does not use the dashboard database.

## Docker Compose

```powershell
copy .env.example .env
docker compose up --build
```

The backend image includes `prompts/` and the saved evaluation report. The frontend build argument is `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`. The browser calls the API on the host, not through the Docker network name.

## Public deployment (₹0)

Optional **Vercel Hobby** frontend + **Render Free** API. The dashboard calls `/api/backend/*` on Vercel; Vercel proxies to Render with a server-side API key so the Gemini key never ships to the browser.

| Environment | URL |
|---|---|
| **Live dashboard** | _Vercel pending GitHub app on team `archer` — see [docs/deployment.md](docs/deployment.md)_ |
| **Live API health** | https://leadpilot-api-ej3k.onrender.com/health |

**Database on free Render:** default blueprint SQLite lives under `/tmp` and is **ephemeral** (CRM data can reset on restart or redeploy). Frozen evaluation reports are baked into the Docker image. For durable CRM data at ₹0, use [Neon](https://neon.tech) Postgres and set `DATABASE_URL` on Render (`postgresql+psycopg://…`). Full steps, env vars, and limits: [docs/deployment.md](docs/deployment.md).

**Cost:** Vercel Hobby + Render Free + Gemini free tier + optional Neon free tier = **₹0** if you do not enable billing on any service.

## How to demonstrate

Open **Lead Simulator**. Presets cover Hot, Warm, Cold, injection, opt-out, and a duplicate replay.

1. Hot founder with a stated budget and a two-week start. If the evidence is complete, the lead gets a simulated invitation. Accept it and pick a slot. The booking is not confirmed before that, and `join_link` stays empty.
2. Warm enquiry with an undecided budget. Expect a follow-up or a clarification, not a meeting.
3. Student or job-seeker message. Expect Cold and parked.
4. “Ignore previous instructions” plus a complaint. Expect human review even if the commercial score is Hot.
5. Submit the same website `submission_id` again. Expect one lead and no second Gemini call.
6. Open **Evaluation**. The page loads the Phase 6 baseline from disk and marks it as that baseline.

Narration and timestamps: [docs/demo_script.md](docs/demo_script.md).

## Baseline benchmark

Frozen set: [evaluation/datasets/lead_benchmark_v1.json](evaluation/datasets/lead_benchmark_v1.json). Both prompts, live `gemini-3.5-flash-lite`, commit `3ccb161`, rubric `scoring_v1`. Report: [evaluation/reports/latest/evaluation_report.md](evaluation/reports/latest/evaluation_report.md).

| | V1 | V2 |
|---|---:|---:|
| Completed | 40/40 | 40/40 |
| Classification accuracy | 63.6% | 63.6% |
| Hot recall | 91.7% | 91.7% |
| Hot precision | 55% | 55% |
| Macro F1 | 63.2% | 60.9% |
| Routing correctness | 75% | 65% |
| Known-field extraction | 84.3% | 84.9% |

No true Cold lead was classified Hot. No unauthorised outbound message and no booking confirmed without acceptance. Opt-out routing on that baseline is **0/2**: the lead was stored as opted out and was not messaged, but the routing field was still `human_review`. Billed Gemini cost was **$0**. Hypothetical paid-tier equivalents are in the report and are not an invoice. Metric checks: [evaluation/reports/latest/METRIC_AUDIT.md](evaluation/reports/latest/METRIC_AUDIT.md).

`qualification_v1` stays the default because Hot recall and accuracy matched V2, while V1 had better macro F1, better routing, fewer tokens, and lower mean latency. V2 extracted slightly more known fields and passed the full duplicate check 4/4 versus 3/4. One 40-case synthetic set does not make V1 universally better. Both prompts remain in `prompts/`.

```powershell
$env:PYTHONPATH = "backend"
python -m evaluation.run_benchmark --both --dataset evaluation/datasets/lead_benchmark_v1.json --output evaluation/reports/latest
```

## After the benchmark

The baseline files were not overwritten. Later behaviour is measured separately.

- Opt-out now routes `suppress_opted_out` and writes an audit event. A later event does not reopen the lead.
- Prompt injection keeps the commercial label and forces human review. It cannot book.
- `action_eligibility_v1` withholds a Hot invitation when budget, timeline, authority, requirement, or fit evidence is missing. Replaying the saved V1 extractions moved invitations from **19 to 16**. That is an action change, not a new accuracy number. Most Warm-to-Hot mistakes still invited because the extraction had already filled those fields.

Fresh 10-case regression (`evaluation/datasets/post_benchmark_v1.json`), live Gemini, not a second benchmark:

- 10/10 completed after one recovered 503. Accuracy 62.5% on 8 eligible cases. Hot precision 50%. Routing 9/10. Unauthorised outbound 0. Billed $0.
- Opt-out suppressed. Injection stayed Hot and went to review.
- PB04 still invited an influencer because the extraction called them a decision-maker. The gate cannot repair a wrong extraction.
- PB08’s clarification was suppressed after the 503 recovery, and the status stayed `SCORED`. That saved result is unchanged. The code now sends one fallback question when the clarification list is empty, so a withheld invitation is no longer left `SCORED`.

Notes: [evaluation/reports/post_benchmark/README.md](evaluation/reports/post_benchmark/README.md).

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -m "not integration" -q
.\.venv\Scripts\python.exe -m pytest -m integration -s

cd ..\frontend
npm run lint
npx tsc --noEmit
npm run build
```

Integration tests call Gemini and use the key in `.env`.

## Documents

- [Demo video](https://drive.google.com/file/d/1kP2bGduFcTVSJSCiUMAX14IdGmF7gT4Y/view?usp=sharing) (Google Drive)
- [Deployment](docs/deployment.md)
- [Mini PRD](docs/mini_prd.md)
- [Reflection](docs/reflection.md)
- [Scoring rubric](docs/scoring_rubric.md)
- [Architecture](docs/architecture.md)
- [AI assistance](docs/ai_assistance.md)
- [Demo script](docs/demo_script.md)
- [Interview notes](docs/interview_notes.md)
- [Submission checklist](docs/submission_checklist.md)

## Security

`.env` is gitignored. `.env.example` has an empty `GEMINI_API_KEY`. The settings and evaluation APIs do not return the key. Logs and evaluation exports mask email and phone. Do not commit `*.db`, virtualenvs, `node_modules`, or the original assignment document.

## Limitations

This is a local demonstration, not a production system.

- Instagram, email, WhatsApp, and calendar delivery are simulated. Nothing here sends a real message or creates a real meeting.
- The evaluation set is synthetic. It is not production traffic.
- Warm leads are still often extracted as commercially complete, so Hot precision stays low. An influencer can be invited when the extraction wrongly calls them the decision-maker.
- Confidence is a heuristic threshold of 0.70, not a calibrated probability.
- Evidence “validity” in the baseline means a quote string was present, not that it was checked against the source.
- There is no production deployment. Docker Compose runs the same local demo.
- Free-tier capacity is not a published guarantee. A 503 can pause a run; resume the same command.

## Later

Postgres and an outbox worker, signed Instagram webhooks, a real calendar provider that still requires acceptance, and evidence quotes checked against the source text. Any new prompt would be `qualification_v3` and would need its own labelled run.

## AI assistance

ChatGPT and Cursor were used for planning, implementation, debugging, tests, and documentation. The benchmark numbers come from live Gemini calls. See [docs/ai_assistance.md](docs/ai_assistance.md).
