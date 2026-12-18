# Deployment (₹0 / free tier)

LeadPilot is designed for a **local demo**. This guide covers an optional **public** deployment on **Vercel Hobby** (Next.js) + **Render Free** (FastAPI Docker) with **no paid plans**.

## Quick checklist (~15 minutes, all free)

1. **Render:** [dashboard.render.com](https://dashboard.render.com) → sign in with GitHub → **New Blueprint** → repo `Ayushmaan-Mishra/leadpilot-ai` → apply `render.yaml`.
2. Set `GEMINI_API_KEY` on the service (free-tier `gemini-3.5-flash-lite`). Copy auto-generated `DEPLOYMENT_API_KEY` from the Render env tab.
3. Note the Render URL, e.g. `https://leadpilot-api.onrender.com`. Wait for `/health` → `ok` (cold start can take ~1 minute).
4. **Vercel:** [vercel.com/new](https://vercel.com/new) → import the same repo → **Root Directory** `frontend` → add env:
   - `NEXT_PUBLIC_API_BASE_URL` = `/api/backend`
   - `BACKEND_URL` = your Render URL (no trailing slash)
   - `LEADPILOT_API_KEY` = same as Render `DEPLOYMENT_API_KEY`
5. Deploy and put the Vercel production URL in the Prewise form and in `README.md` (Public deployment table).

## Architecture

| Piece | Host | Notes |
|---|---|---|
| Dashboard | Vercel Hobby | Browser talks only to `/api/backend/*` on the same origin |
| API | Render Free web service | Docker image from `backend/Dockerfile` |
| LLM | Google Gemini free tier | `GEMINI_API_KEY` only on Render |
| CRM database | See below | Default blueprint uses **ephemeral SQLite** |

## Database (important)

| Option | Cost | Persistence |
|---|---|---|
| **SQLite on Render (`/tmp`)** | ₹0 | **Not durable.** Free containers use an ephemeral disk. Restarts, deploys, or spin-down from idle can **wipe CRM leads**. Evaluation JSON ships inside the image and is unaffected. |
| **Neon Postgres (recommended)** | ₹0 on free tier | Durable. Create a project at [neon.tech](https://neon.tech), copy the pooled `postgresql+psycopg://…` URL, set `DATABASE_URL` on Render. SQLAlchemy models work without schema changes. |

Do not enable Render **persistent disks** or any paid database add-on for this assignment budget.

## Security model

1. `GEMINI_API_KEY` is set **only** on Render.
2. Generate `DEPLOYMENT_API_KEY` on Render (blueprint can auto-generate). Copy the same value to Vercel as `LEADPILOT_API_KEY`.
3. The Next.js route `frontend/src/app/api/backend/[...path]/route.ts` attaches `x-leadpilot-api-key` server-side. It is **not** exposed to the browser.
4. Direct calls to the Render URL without the key receive **401** (except `/health` and read-only `/api/evaluation/*`).
5. Write endpoints are also coarse rate-limited per client IP on the API.

## Render (backend)

1. Push `main` to GitHub.
2. In [Render](https://render.com): **New → Blueprint**, connect `Ayushmaan-Mishra/leadpilot-ai`, apply `render.yaml`.
3. Set **sync: false** env vars when prompted:
   - `GEMINI_API_KEY` — your key (free tier, `gemini-3.5-flash-lite`).
   - `CORS_ORIGINS` — optional; your Vercel URL (e.g. `https://leadpilot-ai.vercel.app`). The dashboard uses the server proxy, so CORS is mainly for manual API testing.
4. After deploy, note the service URL (e.g. `https://leadpilot-api.onrender.com`) and the generated `DEPLOYMENT_API_KEY`.

Free tier services **sleep after ~15 minutes idle**; first request after sleep may take 30–60 seconds (cold start).

## Vercel (frontend)

1. Import the repo with root **frontend** (fastest: open  
   `https://vercel.com/new/import?s=https://github.com/Ayushmaan-Mishra/leadpilot-ai/tree/main/frontend`  
   while signed in to Vercel). Confirm **Root Directory** shows `frontend` and preset **Next.js**.
2. Environment variables (Production):

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `/api/backend` |
| `BACKEND_URL` | Render URL without trailing slash |
| `LEADPILOT_API_KEY` | Same as Render `DEPLOYMENT_API_KEY` |

3. Deploy. Use the production URL in the Prewise form.

## Verify

```text
GET  {RENDER_URL}/health
GET  {VERCEL_URL}/api/backend/health
GET  {VERCEL_URL}/api/backend/api/evaluation/latest
```

Exercise Lead Simulator, bookings, and Evaluation in the browser. Messaging and calendar remain **simulated**.

## What we do not use

- Paid Vercel / Render plans, trials with billing, or persistent Render disks.
- Real Instagram, WhatsApp, or calendar providers.
- Embedding API keys in the frontend bundle.