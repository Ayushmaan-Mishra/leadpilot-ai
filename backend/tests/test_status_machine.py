"""Status transition enforcement tests."""

import pytest

from app.domain.enums import LeadStatus
from app.services.status_machine import (
    InvalidStatusTransition,
    allows_automated_outbound,
    assert_transition,
    can_transition,
)


def test_valid_transitions():
    assert can_transition(LeadStatus.NEW, LeadStatus.QUALIFYING)
    assert can_transition(LeadStatus.QUALIFYING, LeadStatus.SCORED)
    assert can_transition(LeadStatus.SCORED, LeadStatus.FOLLOW_UP_SENT)


def test_invalid_transition_raises():
    with pytest.raises(InvalidStatusTransition):
        assert_transition(LeadStatus.NEW, LeadStatus.MEETING_BOOKED)


def test_opted_out_is_terminal():
    assert can_transition(LeadStatus.OPTED_OUT, LeadStatus.SCORED) is False
    assert allows_automated_outbound(LeadStatus.SCORED, opted_out=True) is False
    assert allows_automated_outbound(LeadStatus.OPTED_OUT, opted_out=False) is False
