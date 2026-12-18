# Interview notes

Answers match the code as of Phase 7. Baseline numbers are from commit `3ccb161` and were not edited.

**Why LangGraph instead of one LLM call?**  
`run_crm_workflow` in `backend/app/agents/crm_workflow.py` is a fixed sequence. Each node can fail, persist, or stop. One call would hide scoring and sending inside the model.

**Why deterministic scoring?**  
`score_lead` in `backend/app/services/scoring.py` applies scoring_v1. A customer cannot instruct the model to become Hot and have that instruction execute. Phase 7 also stopped reducing a Hot label only because injection was detected.

**Why SQLite instead of Supabase?**  
The assignment allows a local database. SQLite keeps leads, webhook ids, rate-limit counters, and the outbox in one file without a hosted project. `app/core/database.py` and `app/core/migrations.py`.

**How does structured output work?**  
`GeminiProvider.generate_structured` asks for `QualificationExtraction`. Pydantic validation failure becomes `GeminiSchemaError`, then a bounded repair. If that still fails, the lead is `Unavailable` and reviewed.

**Retries?**  
Provider retries transport and schema failures up to `LLM_MAX_RETRIES` / `LLM_MAX_REPAIR_ATTEMPTS`. Delivery failures sit on `OutboundAction` and `process_pending_actions` retries them unless the lead has opted out.

**Cross-channel dedup?**  
`resolve_identity` matches normalised email, phone, or Instagram user id. `create_or_merge_lead` merges those. Same display name with different emails stays two leads (`D03`).

**Webhook idempotency?**  
`begin_or_get_webhook_event` keys on source plus external event id. The second call returns `idempotent_replay` and does not call Gemini again.

**Duplicate messages?**  
Action idempotency keys and the messaging provider return the existing delivery when the key repeats. Rate limits also cap outreach.

**Booking state machine?**  
`BOOK_MEETING` creates status `invited` with `customer_accepted=False`. Slot offer, then confirm only after acceptance and a chosen slot. `join_link` is null. See `execute_action` in `app/services/actions.py`.

**Concurrent rate limits?**  
`check_and_consume` holds a per-lead lock and increments before send. `release_consumption` undoes a failed send. Test: `backend/tests/test_rate_limit_concurrency.py`.

**Classification versus routing?**  
The label is Hot/Warm/Cold. Routing is invite, follow up, park, clarify, review, or suppress. A Hot complaint can be commercially Hot and still route to a person. Phase 6 incorrectly left opt-out routing as `human_review` even though status was `OPTED_OUT`. Phase 7 writes `suppress_opted_out`.

**Why is Hot recall high and precision low?**  
Baseline: recall 11/12, precision 11/20. The model often filled budget and authority on Warm messages, and scoring_v1 then crossed 75. No true Cold was labelled Hot.

**Why did V2 route worse?**  
Same labels and Hot recall. V2 mean confidence was about 0.48 versus 0.81, so the 0.70 rule sent more leads to review. Routing was 65% versus 75%. It also used more tokens.

**What changed after the benchmark?**  
Opt-out routing, injection no longer rewrites the class, and `hot_invite_eligible` withholds `book_meeting` when evidence is incomplete. Replaying stored V1 extractions moved invitations from 19 to 16. That is an action change, not a new accuracy number. The 40-case files were not overwritten.

**How would this scale?**  
Replace SQLite with Postgres, run workers on the outbox, and keep the same policy functions. Add auth before exposing the API. The graph does not need to be rewritten to change the database.

**Real Instagram and Google Calendar?**  
Keep `normalise_instagram` and add a verified webhook signature. Swap `SimulatedMessagingProvider` and the calendar provider. Do not let those providers skip opt-out or the booking acceptance check.

**Synthetic evaluation?**  
Forty authored cases can show failure modes. They cannot estimate production precision. The 10 fresh cases are a regression check only.

**AI assistants?**  
See `docs/ai_assistance.md`. ChatGPT and Cursor were used. The live benchmark was real Gemini, not a mock pasted in as the result.
