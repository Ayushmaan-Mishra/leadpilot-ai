"""Replay stored Phase 6 extractions through the current action policy.

Does not call Gemini and does not modify evaluation/reports/latest.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.domain.enums import RoutingDecision
from app.schemas.qualification import QualificationExtraction
from app.services.scoring import score_lead

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evaluation" / "reports" / "latest" / "qualification_v1_results.json"
OUT = ROOT / "evaluation" / "reports" / "post_benchmark" / "policy_replay_v1.json"


def main() -> None:
    payload = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = []
    book_before = book_after = withheld = 0
    for case in payload["cases"]:
        actual = case.get("actual") or {}
        extraction_raw = actual.get("extraction")
        before = actual.get("routing_decision")
        if before == "book_meeting":
            book_before += 1
        after = None
        label = actual.get("score_label")
        if extraction_raw:
            extraction = QualificationExtraction.model_validate(extraction_raw)
            scored = score_lead(
                extraction,
                automation_confidence=float(actual.get("automation_confidence") or extraction.extraction_confidence),
                opted_out=bool(actual.get("opted_out")),
                prompt_injection=bool(case.get("expected", {}).get("prompt_injection")),
                sensitive=bool(actual.get("sensitive")),
            )
            after = scored.routing_decision.value
            label = scored.score_label.value
            if before == RoutingDecision.BOOK_MEETING.value and after != RoutingDecision.BOOK_MEETING.value:
                withheld += 1
        else:
            after = before
        if after == "book_meeting":
            book_after += 1
        rows.append(
            {
                "id": case["id"],
                "baseline_routing": before,
                "replay_routing": after,
                "baseline_label": actual.get("score_label"),
                "replay_label": label,
                "changed": before != after,
            }
        )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "label": "development-set policy replay on Phase 6 V1 extractions; not a new benchmark",
                "source_commit": "3ccb161",
                "action_policy": "action_eligibility_v1",
                "cases": len(rows),
                "book_meeting_before": book_before,
                "book_meeting_after": book_after,
                "invites_withheld": withheld,
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"book_meeting {book_before} -> {book_after}; withheld {withheld}")


if __name__ == "__main__":
    main()
