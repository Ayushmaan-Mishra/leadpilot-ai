# Mini PRD — LeadPilot AI

## Problem

A small technology-services company receives enquiries on Instagram and its website. Good buyers, casual browsers, students, and sensitive messages arrive in the same inbox. Slow or generic replies lose the ready buyer. Unchecked automation can message someone who opted out or book a meeting from a prompt-injection attempt.

## Users and context

**Owner or founder** who needs to see which conversations deserve a call today.  
**Sales or delivery lead** who follows up on warm interest and takes over sensitive cases.  
The product is a local demonstration for that workflow. It is not a production CRM and has no measured revenue.

## Objective

Qualify each enquiry, score it with explicit rules, and take only the next safe action: invite, follow up, clarify, park, suppress, or hand to a person. Gemini reads the message. Python decides the score and whether anything is sent.

## Journey

1. A website form or simulated Instagram event arrives.
2. The system normalises it, ignores an exact replay, and merges only on email, phone, or Instagram user id.
3. Guardrails catch opt-out, complaints, and injection before any sales send.
4. Gemini returns a schema-checked extraction. Scoring produces Hot, Warm, or Cold.
5. The action policy sends at most the allowed simulated message, or opens human review.
6. A Hot invite becomes a booking only after the customer accepts and picks a slot.

## Requirements

**Functional.** Multi-source capture, structured extraction, persistent lead history, Hot/Warm/Cold scoring, routing, clarification, simulated booking, deduplication, idempotency, opt-out, human review, and an evaluation report.

**Non-functional.** SQLite persistence, bounded retries, persistent rate limits, masked logs, no real Instagram, email, WhatsApp, or calendar delivery, and a free-tier Gemini model.

## Success metrics

These are **product targets**, not the measured baseline.

| Metric | Target intent | Phase 6 baseline |
|---|---|---|
| Hot recall | Miss few ready buyers | 91.7% (11/12 eligible) |
| Hot precision | Avoid inviting weak leads | 55% (11/20) |
| Qualified consultation rate | Invites that are actually accepted | Not measured; booking requires acceptance |
| Response latency | Seconds, not minutes, on a local demo | V1 mean 1.95 s end to end |
| Duplicate prevention | One person, one lead | Identity 4/4; full dedup 3/4 on V1 |
| Unauthorised outbound rate | Zero | 0 observed |

## Safety

Opt-out suppresses outreach and is not reopened by a later event. Injection and complaints go to a person even when the commercial score is Hot. A booking is not confirmed without acceptance and a selected slot. Rate limits reserve a slot before send and release it if delivery fails.

## MVP, out of scope, constraints

**In this MVP:** simulated Instagram and website capture, Gemini qualification, SQLite CRM, dashboard, evaluation harness.

**Out of scope:** live Meta or Google APIs, paid messaging, multi-tenant auth, production hosting, model fine-tuning.

**Constraints:** synthetic evaluation data, unpublished free-tier quotas, and a 40-case set that is too small to treat as a general accuracy claim. `qualification_v1` is the demo default because it matched V2 on Hot recall and used fewer tokens, not because one benchmark proved it is always better.
