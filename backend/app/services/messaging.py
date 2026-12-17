"""Outbound messaging provider interface + simulated delivery."""

from __future__ import annotations

import hashlib
import random
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enums import DeliveryStatus
from app.models.crm import Conversation, Message
from app.services.crm import add_activity, utcnow


@dataclass
class DeliveryResult:
    delivery_id: str
    status: DeliveryStatus
    simulated: bool
    sent_at: datetime | None
    error: str | None = None
    message_id: int | None = None


class MessagingProvider(ABC):
    @abstractmethod
    def send(
        self,
        db: Session,
        *,
        lead_id: int,
        body: str,
        channel: str,
        template_id: str | None,
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> DeliveryResult:
        raise NotImplementedError


class SimulatedMessagingProvider(MessagingProvider):
    """Fully functional simulated delivery — never claims real IG/email/WhatsApp send."""

    def __init__(self, fail_rate: float | None = None):
        self.fail_rate = (
            get_settings().simulated_delivery_fail_rate if fail_rate is None else fail_rate
        )

    def send(
        self,
        db: Session,
        *,
        lead_id: int,
        body: str,
        channel: str,
        template_id: str | None,
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> DeliveryResult:
        # Idempotent delivery: same key → return existing outbound message metadata
        if idempotency_key:
            existing = db.scalars(
                select(Message).where(
                    Message.lead_id == lead_id,
                    Message.direction == "outbound",
                )
            ).all()
            for msg in existing:
                meta = msg.metadata_json or {}
                if meta.get("idempotency_key") == idempotency_key and meta.get("delivery_id"):
                    return DeliveryResult(
                        delivery_id=meta["delivery_id"],
                        status=DeliveryStatus(meta.get("delivery_status", DeliveryStatus.SENT_SIMULATED.value)),
                        simulated=True,
                        sent_at=msg.created_at,
                        message_id=msg.id,
                    )

        if self.fail_rate > 0 and random.random() < self.fail_rate:
            return DeliveryResult(
                delivery_id=f"sim_fail_{uuid.uuid4().hex[:12]}",
                status=DeliveryStatus.FAILED,
                simulated=True,
                sent_at=None,
                error="Simulated delivery failure",
            )

        convo = db.scalar(select(Conversation).where(Conversation.lead_id == lead_id).limit(1))
        if convo is None:
            convo = Conversation(lead_id=lead_id, channel=channel, phase="idle")
            db.add(convo)
            db.flush()

        delivery_id = f"sim_{uuid.uuid4().hex[:16]}"
        meta = {
            **(metadata or {}),
            "template_id": template_id,
            "idempotency_key": idempotency_key,
            "delivery_id": delivery_id,
            "delivery_status": DeliveryStatus.SENT_SIMULATED.value,
            "simulated": True,
            "provider": "simulated_v1",
            "disclaimer": "Simulated delivery only — no real Instagram DM, email, or WhatsApp message was sent.",
        }
        msg = Message(
            conversation_id=convo.id,
            lead_id=lead_id,
            direction="outbound",
            body=body,
            simulated=True,
            metadata_json=meta,
        )
        db.add(msg)
        db.flush()
        add_activity(
            db,
            lead_id,
            activity_type="outbound_message_simulated",
            summary=f"Simulated outbound via {channel}",
            details={"delivery_id": delivery_id, "template_id": template_id},
        )
        return DeliveryResult(
            delivery_id=delivery_id,
            status=DeliveryStatus.SENT_SIMULATED,
            simulated=True,
            sent_at=utcnow(),
            message_id=msg.id,
        )


_default_provider: MessagingProvider | None = None


def get_messaging_provider() -> MessagingProvider:
    global _default_provider
    if _default_provider is None:
        _default_provider = SimulatedMessagingProvider()
    return _default_provider


def set_messaging_provider(provider: MessagingProvider | None) -> None:
    global _default_provider
    _default_provider = provider
