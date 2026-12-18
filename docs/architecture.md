# LeadPilot AI — Architecture

Local demonstration. Instagram, email, WhatsApp, and calendar delivery are simulated. Gemini is used only to read and extract.

## A. System

```mermaid
flowchart LR
  sim["Instagram and website simulator"] --> api["FastAPI"]
  api --> graph["LangGraph CRM workflow"]
  graph --> gemini["Gemini qualification"]
  graph --> db["SQLite CRM"]
  graph --> policy["Scoring and action policy"]
  policy --> out["Outbound action outbox"]
  out --> msg["Simulated messaging and calendar"]
  db --> dash["Next.js dashboard"]
  api --> dash
```

## B. Lead workflow

```mermaid
flowchart TD
  capture["Capture"] --> norm["Normalise"]
  norm --> idem["Idempotency"]
  idem --> ident["Identity resolution"]
  ident --> guard["Guardrails"]
  guard --> qual["Qualification"]
  qual --> valid["Schema validation"]
  valid --> crm["CRM persistence"]
  crm --> score["Deterministic scoring"]
  score --> route["Routing and action eligibility"]
  route --> action["Action execution"]
  action --> audit["Audit"]
```

Opt-out and sensitive complaints skip qualification and go to scoring with no extraction.

## C. Hot consultation

```mermaid
sequenceDiagram
  participant Lead
  participant Workflow
  participant Policy
  participant Msg as Simulated messaging
  participant Cal as Simulated calendar
  Lead->>Workflow: Enquiry
  Workflow->>Policy: Extraction and score
  Policy-->>Workflow: book_meeting only if eligible
  Workflow->>Msg: Invitation, not a confirmation
  Lead->>Workflow: Accepts and chooses a slot
  Workflow->>Cal: Hold then confirm slot
  Note over Cal: join_link stays null
```

## D. Error recovery and handover

```mermaid
flowchart TD
  fail["Gemini, schema, or delivery failure"] --> queue["Error queue"]
  queue --> retry["Bounded retry"]
  retry --> ok["Complete"]
  retry --> review["Human review"]
  injection["Injection or complaint"] --> review
  opted["Opt-out"] --> suppress["Suppress communication"]
  review --> owner["Owner accepts and records feedback"]
```

## Responsibilities

| Piece | Role |
|---|---|
| `app/agents/crm_workflow.py` | Ordered LangGraph steps. Gemini never sends a message. |
| `app/services/scoring.py` | scoring_v1 points and action_eligibility_v1. |
| `app/services/actions.py` | Outbox, templates, booking state, rate-limit reservation. |
| `app/services/rate_limits.py` | Reserve before send, release if delivery fails. |
| `app/services/identity.py` | Merge on email, phone, or Instagram user id. Names alone never merge. |
| `frontend` | Reads the API. Evaluation numbers come from the saved baseline JSON. |

## Data

SQLite tables include leads, identities, webhook events, qualifications, scores, messages, outbound actions, bookings, calendar slots, reviews, errors, and audit logs. `scripts/init_db.py` creates the schema. Phase 4 migrations are additive.

Webhook idempotency uses the external event id. Replaying it does not create a second lead or a second Gemini call. A later different event from an opted-out identity stays opted out.

## Why these choices

LangGraph makes the handoff between steps explicit and testable. A single prompt would hide scoring and side effects inside the model. Gemini returns `QualificationExtraction`. If the schema fails, the provider retries a repair a bounded number of times, then the lead is marked unavailable and reviewed. Business thresholds live in Python so a customer sentence cannot set its own score.

Rate limits use a per-lead lock and a database counter. The slot is reserved before the simulated send and released when delivery fails, so concurrent sends cannot all pass a check-then-act race.

## Secrets and customer data

`GEMINI_API_KEY` stays in `.env`. The public settings endpoint and the evaluation API do not return it. Logs and evaluation reports mask email and phone. The dashboard database is separate from the temporary SQLite files used by the benchmark.
