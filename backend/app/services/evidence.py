"""Validate extraction evidence against the supplied customer message."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from app.schemas.qualification import QualificationExtraction


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def quote_supported(quote: str, message: str, *, threshold: float = 0.55) -> bool:
    if not quote or not message:
        return False
    q = _normalise(quote)
    m = _normalise(message)
    if not q:
        return False
    if q in m:
        return True
    # Allow short fuzzy matches for minor punctuation/typo differences
    if len(q) <= 8:
        return q in m
    ratio = SequenceMatcher(None, q, m).find_longest_match(0, len(q), 0, len(m)).size / max(len(q), 1)
    if ratio >= threshold:
        return True
    # Token overlap fallback
    q_tokens = set(q.split())
    m_tokens = set(m.split())
    if not q_tokens:
        return False
    overlap = len(q_tokens & m_tokens) / len(q_tokens)
    return overlap >= 0.7


def validate_evidence(
    extraction: QualificationExtraction,
    message: str,
    context: list[str] | None = None,
) -> tuple[QualificationExtraction, list[str]]:
    """Drop unsupported evidence quotes; return warnings.

    Does not fabricate replacement evidence. Unsupported evidence is removed.
    If a non-unknown field loses all evidence under strict modes, confidence is reduced.
    """
    corpus = "\n".join([message, *(context or [])])
    warnings: list[str] = []
    kept = []
    for item in extraction.evidence:
        if quote_supported(item.quote, corpus):
            kept.append(item)
        else:
            warnings.append(f"unsupported_evidence:{item.field}")

    data = extraction.model_dump()
    data["evidence"] = [e.model_dump() for e in kept]
    if warnings:
        # Conservative confidence penalty — do not invent fields
        data["extraction_confidence"] = max(0.0, float(extraction.extraction_confidence) - 0.1 * min(3, len(warnings)))
    return QualificationExtraction.model_validate(data), warnings
