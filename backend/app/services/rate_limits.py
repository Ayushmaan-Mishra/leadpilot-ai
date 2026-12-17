"""Persistent outbound rate limits — enforced across restarts and concurrent requests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.phase4 import LeadMessageCounter
from app.services.crm import utcnow


@dataclass
class RateLimitDecision:
    allowed: bool
    reason: str | None = None
    count: int = 0
    limit: int = 0
    counter_type: str = ""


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


def check_and_consume(
    db: Session,
    lead_id: int,
    *,
    counter_type: str,
    limit: int,
    consume: bool = True,
) -> RateLimitDecision:
    """Atomically check rolling 24h limit. Call inside a DB transaction.

    counter_type:
      - outreach: unsolicited automated outreach (max 3/24h)
      - warm_followup: unsolicited warm follow-ups (max 1/24h)
      - transactional: booking replies / confirmations (max 5/24h)
    """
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
    if consume:
        _increment(db, lead_id, counter_type, now)
        current += 1
    return RateLimitDecision(
        allowed=True,
        count=current,
        limit=limit,
        counter_type=counter_type,
    )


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
