"""Domain enums for CRM status, scoring, and queue states."""

from __future__ import annotations

from enum import Enum


class LeadStatus(str, Enum):
    NEW = "NEW"
    QUALIFYING = "QUALIFYING"
    AWAITING_CLARIFICATION = "AWAITING_CLARIFICATION"
    SCORED = "SCORED"
    FOLLOW_UP_SENT = "FOLLOW_UP_SENT"
    BOOKING_PENDING = "BOOKING_PENDING"
    MEETING_BOOKED = "MEETING_BOOKED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    HANDED_OVER = "HANDED_OVER"
    NURTURING = "NURTURING"
    PARKED = "PARKED"
    CLOSED = "CLOSED"
    OPTED_OUT = "OPTED_OUT"
    ERROR = "ERROR"


class ScoreLabel(str, Enum):
    HOT = "Hot"
    WARM = "Warm"
    COLD = "Cold"
    UNAVAILABLE = "Unavailable"


class RoutingDecision(str, Enum):
    BOOK_MEETING = "book_meeting"
    SEND_FOLLOW_UP = "send_follow_up"
    NURTURE = "nurture"
    PARK = "park"
    ASK_CLARIFICATION = "ask_clarification"
    HUMAN_REVIEW = "human_review"
    SUPPRESS_OPTED_OUT = "suppress_opted_out"
    NO_ACTION = "no_action"


class WebhookEventStatus(str, Enum):
    RECEIVED = "received"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CONFLICT = "conflict"


class IdentityType(str, Enum):
    EMAIL = "email"
    PHONE = "phone"
    INSTAGRAM_USER = "instagram_user"
    INSTAGRAM_USERNAME = "instagram_username"


class ReviewStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ReviewPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ErrorCategory(str, Enum):
    LLM_TIMEOUT = "llm_timeout"
    LLM_RATE_LIMIT = "llm_rate_limit"
    LLM_MALFORMED = "llm_malformed"
    SCHEMA_VALIDATION = "schema_validation"
    CRM_WRITE = "crm_write"
    WORKFLOW = "workflow"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    UNKNOWN = "unknown"


class ErrorResolution(str, Enum):
    OPEN = "open"
    RETRYING = "retrying"
    RESOLVED = "resolved"
    EXHAUSTED = "exhausted"
    DISMISSED = "dismissed"
