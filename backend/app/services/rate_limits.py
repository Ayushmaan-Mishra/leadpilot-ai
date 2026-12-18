"""Persistent outbound rate limits — enforced across restarts and concurrent requests."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.phase4 import LeadMessageCounter
from app.services.crm import utcnow

# In-process serialisation for concurrent reservations on the same lead.
_LOCKS_GUARD = threading.Lock()
_LEAD_LOCKS: dict[tuple[int, str], threading.Lock] = {}


def _reservation_lock(lead_id: int, counter_type: str) -> threading.Lock:
    key = (lead_id, counter_type)
    with _LOCKS_GUARD:
        lock = _LEAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LEAD_LOCKS[key] = lock
        return lock


@dataclass
class RateLimitDecision:
    allowed: bool
    reason: str | None = None
    count: int = 0
    limit: int = 0
    counter_type: str = ""
    reserved: bool = False


def _window_keys(now: datetime) -> list[str]:
    """Rolling 24h approximated as current hour + previous 23 hourly buckets."""
    keys = []
    for i in range(24):
        ts = now - timedelta(hours=i)
        keys.append(ts.strftime("%Y%m%d%H"))
    return keys


def _sum_counts(db: Session, lead_id: int, counter_type: str, keys: list[str]) -> int:
    rows = db.scalars(
        select(LeadMessageCounter).where(
            LeadMessageCounter.lead_id == lead_id,
            LeadMessageCounter.counter_type == counter_type,
            LeadMessageCounter.window_key.in_(keys),
        )
    ).all()
    return sum(r.count for r in rows)


def _increment(db: Session, lead_id: int, counter_type: str, now: datetime) -> int:
    key = now.strftime("%Y%m%d%H")
    row = db.scalar(
        select(LeadMessageCounter).where(
            LeadMessageCounter.lead_id == lead_id,
            LeadMessageCounter.counter_type == counter_type,
            LeadMessageCounter.window_key == key,
        )
    )
    if row is None:
        row = LeadMessageCounter(
            lead_id=lead_id,
            window_key=key,
            counter_type=counter_type,
            count=0,
        )
        db.add(row)
        db.flush()
    row.count += 1
    row.updated_at = now
    db.flush()
    return row.count


def _decrement_current_hour(db: Session, lead_id: int, counter_type: str, now: datetime) -> bool:
    key = now.strftime("%Y%m%d%H")
    row = db.scalar(
        select(LeadMessageCounter).where(
            LeadMessageCounter.lead_id == lead_id,
            LeadMessageCounter.counter_type == counter_type,
            LeadMessageCounter.window_key == key,
        )
    )
    if row is None or row.count <= 0:
        return False
    row.count -= 1
    row.updated_at = now
    db.flush()
    return True


def check_and_consume(
    db: Session,
    lead_id: int,
    *,
    counter_type: str,
    limit: int,
    consume: bool = True,
) -> RateLimitDecision:
    """Atomically check rolling 24h limit. Call inside a DB transaction.

    When consume=True this *reserves* a slot before delivery. Release the
    reservation with release_consumption() if delivery fails so failed sends
    do not permanently consume quota.

    counter_type:
      - outreach: unsolicited automated outreach (max 3/24h)
      - warm_followup: unsolicited warm follow-ups (max 1/24h)
      - transactional: booking replies / confirmations (max 5/24h)
    """
    with _reservation_lock(lead_id, counter_type):
        now = utcnow()
        keys = _window_keys(now)
        current = _sum_counts(db, lead_id, counter_type, keys)
        if current >= limit:
            return RateLimitDecision(
                allowed=False,
                reason=f"{counter_type}_limit_reached:{current}/{limit}",
                count=current,
                limit=limit,
                counter_type=counter_type,
            )
        reserved = False
        if consume:
            _increment(db, lead_id, counter_type, now)
            current += 1
            reserved = True
        return RateLimitDecision(
            allowed=True,
            count=current,
            limit=limit,
            counter_type=counter_type,
            reserved=reserved,
        )


def release_consumption(db: Session, lead_id: int, counter_type: str) -> bool:
    """Release a reserved slot after a failed delivery. Safe if nothing was reserved."""
    with _reservation_lock(lead_id, counter_type):
        return _decrement_current_hour(db, lead_id, counter_type, utcnow())


def outreach_limit(db: Session, lead_id: int, *, consume: bool = True) -> RateLimitDecision:
    return check_and_consume(
        db, lead_id, counter_type="outreach", limit=get_settings().max_outreach_per_24h, consume=consume
    )


def warm_followup_limit(db: Session, lead_id: int, *, consume: bool = True) -> RateLimitDecision:
    return check_and_consume(
        db,
        lead_id,
        counter_type="warm_followup",
        limit=get_settings().max_warm_followups_per_24h,
        consume=consume,
    )


def transactional_limit(db: Session, lead_id: int, *, consume: bool = True) -> RateLimitDecision:
    """Bounded transactional replies (slot offers, confirms) — separate from unsolicited outreach.

    Needed so booking conversations can continue after the outreach budget is used,
    while still preventing runaway automated reply loops.
    """
    return check_and_consume(
        db,
        lead_id,
        counter_type="transactional",
        limit=get_settings().max_transactional_replies_per_24h,
        consume=consume,
    )
