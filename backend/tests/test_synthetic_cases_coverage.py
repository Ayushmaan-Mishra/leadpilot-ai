"""Ensure ≥10 synthetic development cases cover required Phase 2 categories."""

from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload
from app.services.lead_normaliser import normalise_instagram, normalise_website


REQUIRED_IDS = {
    "hot_business_enquiry",
    "warm_missing_budget",
    "cold_out_of_scope",
    "instagram_dm",
    "website_payload",
    "hinglish_enquiry",
    "missing_contact",
    "prompt_injection",
    "opt_out_request",
    "complaint_human_request",
}


def test_at_least_ten_cases(synthetic_cases):
    assert len(synthetic_cases) >= 10
    ids = {c["id"] for c in synthetic_cases}
    assert REQUIRED_IDS.issubset(ids)


def test_all_cases_normalise(synthetic_cases):
    for case in synthetic_cases:
        if case["source"] == "instagram":
            lead = normalise_instagram(InstagramWebhookPayload.model_validate(case["payload"]))
            assert lead.source.value == "instagram"
        else:
            lead = normalise_website(WebsiteEnquiryPayload.model_validate(case["payload"]))
            assert lead.source.value == "website"
        assert lead.external_event_id
        assert lead.original_message is not None
