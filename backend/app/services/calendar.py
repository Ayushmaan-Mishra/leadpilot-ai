"""Calendar provider interface + simulated availability (Asia/Kolkata default)."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enums import SlotStatus
from app.models.phase4 import CalendarSlot
from app.services.crm import utcnow


class CalendarProvider(ABC):
    @abstractmethod
    def ensure_future_slots(self, db: Session) -> list[CalendarSlot]:
        raise NotImplementedError

    @abstractmethod
    def list_available(self, db: Session, *, limit: int = 5) -> list[CalendarSlot]:
        raise NotImplementedError


class SimulatedCalendarProvider(CalendarProvider):
    """Generates real future weekday slots in business hours — never hardcodes expired dates."""

    def __init__(self, tz_name: str | None = None, duration: int | None = None):
        settings = get_settings()
        self.tz_name = tz_name or settings.business_timezone
        self.tz = ZoneInfo(self.tz_name)
        self.duration = duration or settings.consultation_duration_minutes
        self.days_ahead = settings.calendar_days_ahead

    def ensure_future_slots(self, db: Session) -> list[CalendarSlot]:
        now_local = datetime.now(self.tz)
        created: list[CalendarSlot] = []
        hours = [10, 12, 15, 17]  # business hours IST
        for day_offset in range(1, self.days_ahead + 1):
            day = (now_local + timedelta(days=day_offset)).date()
            if day.weekday() >= 5:  # skip Sat/Sun
                continue
            for hour in hours:
                start_local = datetime(day.year, day.month, day.day, hour, 0, tzinfo=self.tz)
                if start_local <= now_local:
                    continue
                start_utc = start_local.astimezone(timezone.utc)
                end_utc = start_utc + timedelta(minutes=self.duration)
                existing = db.scalar(
                    select(CalendarSlot).where(
                        CalendarSlot.starts_at == start_utc,
                        CalendarSlot.timezone == self.tz_name,
                    )
                )
                if existing:
                    continue
                slot = CalendarSlot(
                    slot_public_id=str(uuid.uuid4()),
                    starts_at=start_utc,
                    ends_at=end_utc,
                    timezone=self.tz_name,
                    duration_minutes=self.duration,
                    status=SlotStatus.AVAILABLE.value,
                )
                db.add(slot)
                created.append(slot)
        db.flush()
        return created

    def list_available(self, db: Session, *, limit: int = 5) -> list[CalendarSlot]:
        self.ensure_future_slots(db)
        now = utcnow()
        # Expire held slots past hold time
        held = db.scalars(
            select(CalendarSlot).where(CalendarSlot.status == SlotStatus.HELD.value)
        ).all()
        for slot in held:
            exp = slot.hold_expires_at
            if exp is not None:
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp < now:
                    slot.status = SlotStatus.AVAILABLE.value
                    slot.held_by_lead_id = None
                    slot.hold_expires_at = None

        rows = db.scalars(
            select(CalendarSlot)
            .where(CalendarSlot.status == SlotStatus.AVAILABLE.value)
            .order_by(CalendarSlot.starts_at.asc())
        ).all()
        available = []
        for slot in rows:
            starts = slot.starts_at
            if starts.tzinfo is None:
                starts = starts.replace(tzinfo=timezone.utc)
            if starts > now:
                available.append(slot)
            if len(available) >= limit:
                break
        return available

    def get_slot(self, db: Session, slot_public_id: str) -> CalendarSlot | None:
        return db.scalar(
            select(CalendarSlot).where(CalendarSlot.slot_public_id == slot_public_id)
        )


_calendar: SimulatedCalendarProvider | None = None


def get_calendar_provider() -> SimulatedCalendarProvider:
    global _calendar
    if _calendar is None:
        _calendar = SimulatedCalendarProvider()
    return _calendar
