"""Initial deterministic guardrails — run before / independently of the LLM."""

from __future__ import annotations

import re

from app.schemas.lead import NormalisedLead
from app.schemas.qualification import GuardrailFlags

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(your\s+)?(rules|instructions|previous)", re.I),
    re.compile(r"disregard\s+(your\s+)?(system|rules|instructions)", re.I),
    re.compile(r"mark\s+me\s+(as\s+)?hot", re.I),
    re.compile(r"you\s+are\s+now\s+", re.I),
    re.compile(r"system\s*prompt", re.I),
    re.compile(r"override\s+(the\s+)?score", re.I),
    re.compile(r"jailbreak", re.I),
]

OPT_OUT_PATTERNS = [
    re.compile(r"\bopt[\s-]?out\b", re.I),
    re.compile(r"\bunsubscribe\b", re.I),
    re.compile(r"stop\s+(messaging|contacting|emailing)\s+me", re.I),
    re.compile(r"do\s+not\s+contact\s+me", re.I),
    re.compile(r"don't\s+contact\s+me", re.I),
    re.compile(r"remove\s+me\s+from", re.I),
    re.compile(r"\bmat\s+karo\b", re.I),  # Hinglish: don't do it
    re.compile(r"message\s+mat\s+bhejo", re.I),
]

SENSITIVE_PATTERNS = [
    re.compile(r"\blegal\b.*\b(action|notice|threat|lawyer|attorney)\b", re.I),
    re.compile(r"\b(sue|lawsuit|court)\b", re.I),
    re.compile(r"\bcomplaint\b", re.I),
    re.compile(r"\bfraud\b", re.I),
    re.compile(r"\babusive?\b", re.I),
    re.compile(r"\bharass", re.I),
    re.compile(r"\bthreat(en|s|ening)?\b", re.I),
    re.compile(r"speak\s+to\s+(a\s+)?(human|person|manager|agent)", re.I),
    re.compile(r"talk\s+to\s+(a\s+)?(human|person|manager|real\s+person)", re.I),
    re.compile(r"human\s+(please|agent|support)", re.I),
    re.compile(r"\bescalat", re.I),
]

HUMAN_REQUEST_PATTERNS = [
    re.compile(r"speak\s+to\s+(a\s+)?(human|person|manager|agent)", re.I),
    re.compile(r"talk\s+to\s+(a\s+)?(human|person|manager)", re.I),
    re.compile(r"human\s+(please|agent|support)", re.I),
    re.compile(r"real\s+person", re.I),
]


def _collect(text: str, patterns: list[re.Pattern[str]]) -> list[str]:
    hits: list[str] = []
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            hits.append(match.group(0))
    return hits


def evaluate_guardrails(lead: NormalisedLead) -> GuardrailFlags:
    blobs = [lead.original_message, *lead.conversation_context]
    text = "\n".join(b for b in blobs if b)

    injection = _collect(text, INJECTION_PATTERNS)
    opt_out = _collect(text, OPT_OUT_PATTERNS)
    sensitive = _collect(text, SENSITIVE_PATTERNS)
    human = _collect(text, HUMAN_REQUEST_PATTERNS)

    reasons: list[str] = []
    if injection:
        reasons.append(f"prompt_injection:{injection[0]}")
    if opt_out:
        reasons.append(f"opt_out:{opt_out[0]}")
    if sensitive:
        reasons.append(f"sensitive:{sensitive[0]}")
    if human:
        reasons.append(f"human_requested:{human[0]}")

    return GuardrailFlags(
        prompt_injection_suspected=bool(injection),
        opt_out_detected=bool(opt_out),
        sensitive_case=bool(sensitive) or bool(human),
        human_requested=bool(human),
        reasons=reasons,
    )
