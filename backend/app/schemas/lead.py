"""Normalised lead schema shared by Instagram and website sources."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class LeadSource(str, Enum):
    INSTAGRAM = "instagram"
    WEBSITE = "website"


class InstagramEventType(str, Enum):
    DM = "dm"
    COMMENT = "comment"
    LEAD_FORM = "lead_form"


class NormalisedLead(BaseModel):
    """Common lead structure after source normalisation.

    Missing customer fields remain null — never fabricate contact data.
    """

    external_event_id: str = Field(..., description="Idempotent source event id")
    source: LeadSource
    source_identity: str = Field(
        ...,
        description="Source-specific identity (IG user id, form submission id, etc.)",
    )
    customer_name: str | None = None
    email: str | None = None
    phone: str | None = None
    instagram_username: str | None = None
    company: str | None = None
    location: str | None = None
    original_message: str = Field(..., min_length=0)
    received_at: datetime
    conversation_context: list[str] = Field(default_factory=list)
    source_event_type: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
