"""Concurrent outbound reservation must not exceed configured limits."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from app.core import database as dbm
from app.models.crm import Lead
from app.services.crm import utcnow
from app.services.rate_limits import check_and_consume, release_consumption


def _lead() -> int:
    db = dbm.SessionLocal()
    try:
        lead = Lead(
            public_id="rate-conc-1",
            primary_source="website",
            sources_json=["website"],
            status="NEW",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(lead)
        db.commit()
        db.refresh(lead)
        return lead.id
    finally:
        db.close()


def test_concurrent_reservations_cannot_exceed_limit():
    lead_id = _lead()
    results: list[bool] = []
    barrier = threading.Barrier(2)

    def attempt():
        db = dbm.SessionLocal()
        try:
            barrier.wait(timeout=5)
            decision = check_and_consume(db, lead_id, counter_type="warm_followup", limit=1, consume=True)
            db.commit()
            results.append(decision.allowed)
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(attempt), pool.submit(attempt)]
        for f in futs:
            f.result(timeout=10)

    assert results.count(True) == 1
    assert results.count(False) == 1


def test_failed_reservation_can_be_released():
    lead_id = _lead()
    db = dbm.SessionLocal()
    try:
        first = check_and_consume(db, lead_id, counter_type="outreach", limit=1, consume=True)
        assert first.allowed is True
        db.commit()
        blocked = check_and_consume(db, lead_id, counter_type="outreach", limit=1, consume=True)
        assert blocked.allowed is False
        released = release_consumption(db, lead_id, "outreach")
        assert released is True
        db.commit()
        again = check_and_consume(db, lead_id, counter_type="outreach", limit=1, consume=True)
        assert again.allowed is True
    finally:
        db.close()
