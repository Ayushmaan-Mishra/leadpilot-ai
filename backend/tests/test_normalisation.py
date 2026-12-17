"""Lead capture and normalisation tests."""

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.lead import LeadSource
from app.services.lead_normaliser import normalise_instagram, normalise_website
from app.schemas.webhooks import InstagramWebhookPayload, WebsiteEnquiryPayload

client = TestClient(app)


def test_normalise_instagram_dm(synthetic_cases):
    case = next(c for c in synthetic_cases if c["id"] == "instagram_dm")
    lead = normalise_instagram(InstagramWebhookPayload.model_validate(case["payload"]))
    assert lead.source == LeadSource.INSTAGRAM
    assert lead.external_event_id == "ig-dm-004"
    assert lead.instagram_username == "neha.ops"
    assert lead.email is None
    assert "lead automation" in lead.original_message.lower()
    assert lead.conversation_context


def test_normalise_website(synthetic_cases):
    case = next(c for c in synthetic_cases if c["id"] == "website_payload")
    lead = normalise_website(WebsiteEnquiryPayload.model_validate(case["payload"]))
    assert lead.source == LeadSource.WEBSITE
    assert lead.email == "kabir@northwind.example"
    assert lead.company == "Northwind Logistics"
    assert lead.phone == "+91 90000 11111"


def test_does_not_fabricate_missing_contact(synthetic_cases):
    case = next(c for c in synthetic_cases if c["id"] == "missing_contact")
    lead = normalise_website(WebsiteEnquiryPayload.model_validate(case["payload"]))
    assert lead.email is None
    assert lead.phone is None
    assert lead.customer_name is None


def test_webhook_instagram_normalise_only(synthetic_cases):
    case = next(c for c in synthetic_cases if c["id"] == "instagram_dm")
    response = client.post(
        "/api/webhooks/instagram?qualify=false",
        json=case["payload"],
    )
    assert response.status_code == 200
    body = response.json()
    assert body["normalised_lead"]["source"] == "instagram"
    assert body["normalised_lead"]["instagram_username"] == "neha.ops"
    assert body["extraction"] is None


def test_webhook_website_normalise_only(synthetic_cases):
    case = next(c for c in synthetic_cases if c["id"] == "hot_business_enquiry")
    response = client.post(
        "/api/webhooks/website?qualify=false",
        json=case["payload"],
    )
    assert response.status_code == 200
    body = response.json()
    assert body["normalised_lead"]["source"] == "website"
    assert body["normalised_lead"]["customer_name"] == "Ananya Mehta"


def test_instagram_comment_and_lead_form(synthetic_cases):
    comment = next(c for c in synthetic_cases if c["id"] == "instagram_comment")
    form = next(c for c in synthetic_cases if c["id"] == "instagram_lead_form")
    c_lead = normalise_instagram(InstagramWebhookPayload.model_validate(comment["payload"]))
    f_lead = normalise_instagram(InstagramWebhookPayload.model_validate(form["payload"]))
    assert c_lead.source_event_type == "comment"
    assert f_lead.source_event_type == "lead_form"
    assert f_lead.email == "meera.joshi@example.com"
    assert f_lead.customer_name == "Meera Joshi"
