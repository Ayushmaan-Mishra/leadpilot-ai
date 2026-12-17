"""Deterministic identity normalisation and cross-channel resolution."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import IdentityType
from app.models.crm import Lead, LeadIdentity
from app.schemas.lead import NormalisedLead


def normalise_email(email: str | None) -> str | None:
    if not email:
        return None
    cleaned = email.strip().lower()
    return cleaned or None


def normalise_phone(phone: str | None) -> str | None:
    """Normalise phones to digits-only, keeping a leading country code when present.

    Indian numbers often arrive as +91… — we keep full digit string.
    Do not invent country codes when absent.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 8:
        return None
    # Strip a single leading 0 for local formats but keep country codes
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return digits


@dataclass
class IdentityMatch:
    lead: Lead | None = None
    matched_on: list[str] = field(default_factory=list)
    conflict: bool = False
    conflict_reason: str | None = None
    candidate_lead_ids: list[int] = field(default_factory=list)


def harvest_contact_from_text(text: str | None) -> tuple[str | None, str | None]:
    """Deterministic contact harvest from free text (not LLM). Used for early identity linking."""
    if not text:
        return None, None
    email_match = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
    phone_match = re.search(r"(?<!\w)(?:\+?\d[\d\s\-()]{7,}\d)", text)
    email = normalise_email(email_match.group(0) if email_match else None)
    phone = normalise_phone(phone_match.group(0) if phone_match else None)
    return email, phone


def collect_identities(lead: NormalisedLead, extraction_email: str | None = None, extraction_phone: str | None = None) -> list[tuple[str, str]]:
    identities: list[tuple[str, str]] = []
    harvested_email, harvested_phone = harvest_contact_from_text(lead.original_message)
    email = normalise_email(extraction_email or lead.email or harvested_email)
    phone = normalise_phone(extraction_phone or lead.phone or harvested_phone)
    if email:
        identities.append((IdentityType.EMAIL.value, email))
    if phone:
        identities.append((IdentityType.PHONE.value, phone))
    if lead.source.value == "instagram" and lead.source_identity and lead.source_event_type in {
        "dm",
        "comment",
        None,
    }:
        # source_identity for DM/comment is platform user id
        if lead.source_event_type in {"dm", "comment"}:
            identities.append((IdentityType.INSTAGRAM_USER.value, lead.source_identity.strip()))
    if lead.instagram_username:
        identities.append(
            (IdentityType.INSTAGRAM_USERNAME.value, lead.instagram_username.strip().lstrip("@").lower())
        )
    # lead_form uses leadgen_id as source_identity — not a person identity by itself
    return identities


def resolve_identity(
    db: Session,
    normalised: NormalisedLead,
    *,
    extraction_email: str | None = None,
    extraction_phone: str | None = None,
) -> IdentityMatch:
    """Resolve to one lead when a reliable shared identifier exists.

    Matching keys: normalised email, normalised phone, Instagram user id,
    or previously linked verified identities. Names/companies alone never merge.
    Conflicting identifiers across different leads → human review (conflict=True).
    """
    identities = collect_identities(normalised, extraction_email, extraction_phone)
    if not identities:
        return IdentityMatch()

    lead_hits: dict[int, set[str]] = {}
    for itype, ivalue in identities:
        rows = db.scalars(
            select(LeadIdentity).where(
                LeadIdentity.identity_type == itype,
                LeadIdentity.identity_value == ivalue,
                LeadIdentity.verified.is_(True),
            )
        ).all()
        for row in rows:
            lead_hits.setdefault(row.lead_id, set()).add(f"{itype}:{ivalue}")

    if not lead_hits:
        return IdentityMatch()

    if len(lead_hits) == 1:
        lead_id = next(iter(lead_hits))
        lead = db.get(Lead, lead_id)
        return IdentityMatch(lead=lead, matched_on=sorted(lead_hits[lead_id]))

    # Multiple distinct leads share some of these identifiers → conflict
    return IdentityMatch(
        conflict=True,
        conflict_reason=(
            "Conflicting verified identities matched multiple leads; "
            "refusing automatic merge. Requires reliable shared identifier review."
        ),
        candidate_lead_ids=sorted(lead_hits.keys()),
        matched_on=sorted({m for matches in lead_hits.values() for m in matches}),
    )
