"""Code-enforced lead status transitions."""

from __future__ import annotations

from app.domain.enums import LeadStatus

ALLOWED_TRANSITIONS: dict[LeadStatus, set[LeadStatus]] = {
    LeadStatus.NEW: {
        LeadStatus.QUALIFYING,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.OPTED_OUT,
        LeadStatus.ERROR,
    },
    LeadStatus.QUALIFYING: {
        LeadStatus.AWAITING_CLARIFICATION,
        LeadStatus.SCORED,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.OPTED_OUT,
        LeadStatus.ERROR,
    },
    LeadStatus.AWAITING_CLARIFICATION: {
        LeadStatus.QUALIFYING,
        LeadStatus.SCORED,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.OPTED_OUT,
        LeadStatus.PARKED,
        LeadStatus.ERROR,
    },
    LeadStatus.SCORED: {
        LeadStatus.FOLLOW_UP_SENT,
        LeadStatus.BOOKING_PENDING,
        LeadStatus.NURTURING,
        LeadStatus.PARKED,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.CLOSED,
    },
    LeadStatus.FOLLOW_UP_SENT: {
        LeadStatus.BOOKING_PENDING,
        LeadStatus.AWAITING_CLARIFICATION,
        LeadStatus.NURTURING,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.CLOSED,
    },
    LeadStatus.BOOKING_PENDING: {
        LeadStatus.MEETING_BOOKED,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.CLOSED,
    },
    LeadStatus.MEETING_BOOKED: {
        LeadStatus.HANDED_OVER,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
        LeadStatus.HUMAN_REVIEW,
    },
    LeadStatus.HUMAN_REVIEW: {
        LeadStatus.SCORED,
        LeadStatus.HANDED_OVER,
        LeadStatus.NURTURING,
        LeadStatus.PARKED,
        LeadStatus.QUALIFYING,
        LeadStatus.OPTED_OUT,
        LeadStatus.CLOSED,
        LeadStatus.ERROR,
    },
    LeadStatus.HANDED_OVER: {LeadStatus.CLOSED, LeadStatus.OPTED_OUT},
    LeadStatus.NURTURING: {
        LeadStatus.FOLLOW_UP_SENT,
        LeadStatus.PARKED,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.PARKED: {
        LeadStatus.NURTURING,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.CLOSED: set(),  # terminal unless human reopens via dedicated path
    LeadStatus.OPTED_OUT: set(),  # terminal — no auto reopen without consent mechanism
    LeadStatus.ERROR: {
        LeadStatus.QUALIFYING,
        LeadStatus.HUMAN_REVIEW,
        LeadStatus.OPTED_OUT,
        LeadStatus.CLOSED,
    },
}


class InvalidStatusTransition(ValueError):
    def __init__(self, current: LeadStatus, target: LeadStatus):
        self.current = current
        self.target = target
        super().__init__(
            f"Invalid status transition: {current.value} → {target.value}"
        )


def parse_status(value: str | LeadStatus) -> LeadStatus:
    if isinstance(value, LeadStatus):
        return value
    return LeadStatus(value)


def can_transition(current: LeadStatus | str, target: LeadStatus | str) -> bool:
    cur = parse_status(current)
    tgt = parse_status(target)
    if cur == tgt:
        return True
    return tgt in ALLOWED_TRANSITIONS.get(cur, set())


def assert_transition(current: LeadStatus | str, target: LeadStatus | str) -> LeadStatus:
    cur = parse_status(current)
    tgt = parse_status(target)
    if cur == tgt:
        return tgt
    if tgt not in ALLOWED_TRANSITIONS.get(cur, set()):
        raise InvalidStatusTransition(cur, tgt)
    return tgt


def allows_automated_outbound(status: LeadStatus | str, *, opted_out: bool) -> bool:
    if opted_out:
        return False
    st = parse_status(status)
    return st not in {LeadStatus.OPTED_OUT, LeadStatus.CLOSED, LeadStatus.ERROR}
