"""Inbound webhook payload schemas (Instagram-style and website-style)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class InstagramDMPayload(BaseModel):
    event_id: str
    event_type: Literal["dm"] = "dm"
    sender_id: str
    username: str | None = None
    text: str
    timestamp: datetime | None = None
    thread_messages: list[str] = Field(default_factory=list)


class InstagramCommentPayload(BaseModel):
    event_id: str
    event_type: Literal["comment"] = "comment"
    commenter_id: str
    username: str | None = None
    comment_text: str
    media_id: str | None = None
    timestamp: datetime | None = None


class InstagramLeadFormPayload(BaseModel):
    event_id: str
    event_type: Literal["lead_form"] = "lead_form"
    leadgen_id: str
    form_id: str | None = None
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    city: str | None = None
    message: str | None = None
    username: str | None = None
    timestamp: datetime | None = None


class InstagramWebhookPayload(BaseModel):
    """Accepts DM, comment, or lead-form Instagram-style events."""

    event_id: str
    event_type: Literal["dm", "comment", "lead_form"]
    # Shared / optional fields across variants
    sender_id: str | None = None
    commenter_id: str | None = None
    leadgen_id: str | None = None
    username: str | None = None
    text: str | None = None
    comment_text: str | None = None
    message: str | None = None
    media_id: str | None = None
    form_id: str | None = None
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    city: str | None = None
    thread_messages: list[str] = Field(default_factory=list)
    timestamp: datetime | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_by_event_type(self) -> "InstagramWebhookPayload":
        if self.event_type == "dm":
            if not self.sender_id or self.text is None:
                raise ValueError("dm events require sender_id and text")
        elif self.event_type == "comment":
            if not self.commenter_id or self.comment_text is None:
                raise ValueError("comment events require commenter_id and comment_text")
        elif self.event_type == "lead_form":
            if not self.leadgen_id:
                raise ValueError("lead_form events require leadgen_id")
        return self


class WebsiteEnquiryPayload(BaseModel):
    submission_id: str
    form_name: str | None = "website_enquiry"
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    location: str | None = None
    message: str
    page_url: str | None = None
    utm_source: str | None = None
    submitted_at: datetime | None = None
    prior_messages: list[str] = Field(default_factory=list)
