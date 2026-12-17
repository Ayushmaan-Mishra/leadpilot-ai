"""Identity normalisation and cross-channel deduplication tests."""

from app.core import database as db_module
from app.schemas.lead import LeadSource, NormalisedLead
from app.services.crm import create_or_merge_lead, new_correlation_id
from app.services.identity import normalise_email, normalise_phone, resolve_identity
from datetime import datetime, timezone


def test_email_phone_normalisation():
    assert normalise_email("  Ana.Mehta@Example.COM ") == "ana.mehta@example.com"
    assert normalise_phone("+91 98765 43210") == "919876543210"
    assert normalise_phone("09876543210") == "9876543210"
    assert normalise_phone("123") is None


def test_cross_channel_merge_on_email():
    db = db_module.SessionLocal()
    try:
        web = NormalisedLead(
            external_event_id="web-1",
            source=LeadSource.WEBSITE,
            source_identity="web-1",
            customer_name="Ananya",
            email="ananya@brightretail.in",
            phone="+91 98765 43210",
            original_message="Need CRM",
            received_at=datetime.now(timezone.utc),
        )
        lead1 = create_or_merge_lead(db, web, correlation_id=new_correlation_id())
        db.commit()

        ig = NormalisedLead(
            external_event_id="ig-1",
            source=LeadSource.INSTAGRAM,
            source_identity="ig_user_1",
            email="Ananya@BrightRetail.in",
            instagram_username="ananya.ops",
            original_message="Also interested via IG",
            received_at=datetime.now(timezone.utc),
            source_event_type="dm",
        )
        match = resolve_identity(db, ig)
        assert match.lead is not None
        assert match.lead.id == lead1.id
        lead2 = create_or_merge_lead(db, ig, correlation_id=new_correlation_id(), match_lead=match.lead)
        db.commit()
        assert lead2.id == lead1.id
        assert "instagram" in lead2.sources_json
        assert "website" in lead2.sources_json
    finally:
        db.close()


def test_name_alone_does_not_merge():
    db = db_module.SessionLocal()
    try:
        a = NormalisedLead(
            external_event_id="a",
            source=LeadSource.WEBSITE,
            source_identity="a",
            customer_name="John Smith",
            company="Acme",
            original_message="hello",
            received_at=datetime.now(timezone.utc),
        )
        create_or_merge_lead(db, a, correlation_id=new_correlation_id())
        db.commit()
        b = NormalisedLead(
            external_event_id="b",
            source=LeadSource.INSTAGRAM,
            source_identity="igx",
            customer_name="John Smith",
            company="Acme",
            original_message="hello again",
            received_at=datetime.now(timezone.utc),
            source_event_type="dm",
        )
        match = resolve_identity(db, b)
        assert match.lead is None
        assert match.conflict is False
    finally:
        db.close()
