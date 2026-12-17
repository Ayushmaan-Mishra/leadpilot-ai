# LeadPilot AI — Message Template Pack (messages_v1)

Versioned **approved** outbound templates for Phase 4. All delivery is **simulated**.

## Rules

1. Never invent prices, discounts, availability, commitments, or customer facts.
2. Omit unknown personalisation fields gracefully.
3. English / Hindi / Hinglish variants where listed.
4. Templates cannot trigger external side effects — the action engine decides eligibility.

## Templates

| ID | Purpose |
|---|---|
| `hot_consultation_invite_v1` | Invite Hot lead to book a consultation |
| `warm_followup_v1` | Personalised Warm follow-up |
| `clarification_v1` | Clarifying question wrapper |
| `slot_offer_v1` | Offer available consultation slots |
| `booking_confirm_v1` | Confirm simulated booking |
| `booking_reschedule_v1` | Reschedule acknowledgement |
| `booking_cancel_v1` | Cancellation acknowledgement |
| `nurture_v1` | Low-touch nurture |
| `handover_ack_v1` | Human handover acknowledgement (policy permitting) |

See `templates_v1.json` and `app/services/templates.py`.

## Delivery

Templates are rendered only after the action engine passes eligibility (opt-out, sensitive, rate limits, duplicates). The simulated messaging provider persists the body with `simulated=true` and never claims a real channel send.
