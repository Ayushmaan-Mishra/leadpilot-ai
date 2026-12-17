"""Approved message templates — never invent prices/availability/commitments."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.core.config import PROJECT_ROOT, get_settings

Lang = Literal["en", "hi", "hinglish"]


@lru_cache(maxsize=1)
def _load_pack() -> dict:
    path = PROJECT_ROOT / "prompts" / "messages" / "templates_v1.json"
    return json.loads(path.read_text(encoding="utf-8"))


def render_template(
    template_id: str,
    *,
    language: Lang = "en",
    name: str | None = None,
    company: str | None = None,
    service: str | None = None,
    question: str | None = None,
    missing_prompt: str | None = None,
    slots_block: str | None = None,
    booking_ref: str | None = None,
    when_local: str | None = None,
    meeting_label: str | None = None,
) -> tuple[str, str]:
    pack = _load_pack()
    templates = pack["templates"]
    if template_id not in templates:
        raise KeyError(f"Unknown template: {template_id}")
    variants = templates[template_id]
    text = variants.get(language) or variants["en"]
    company_clause = f" from {company}" if company else ""
    safe = {
        "name": name or "there",
        "company_clause": company_clause,
        "service": service or "our services",
        "question": question or "",
        "missing_prompt": missing_prompt or "Could you share a bit more about budget or timeline when convenient?",
        "slots_block": slots_block or "(no slots available right now)",
        "booking_ref": booking_ref or "",
        "when_local": when_local or "",
        "meeting_label": meeting_label
        or "SIMULATED Google Meet / Teams consultation (no real join link)",
    }
    # Graceful omit: leave blanks rather than inventing
    rendered = text
    for key, value in safe.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    return rendered, pack.get("version", "messages_v1")
