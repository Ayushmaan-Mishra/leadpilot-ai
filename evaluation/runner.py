"""Execute frozen cases through the real CRM workflow on an isolated SQLite database."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from evaluation.matching import field_correctness
from evaluation.metrics import classify_failure
from evaluation.sanitize import sanitize_mapping
from evaluation.schema import EvalCase, LeadBenchmarkDataset

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_dataset(path: Path) -> LeadBenchmarkDataset:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return LeadBenchmarkDataset.model_validate(raw)


def quota_preflight(*, model: str) -> dict[str, Any]:
    """Tiny live ping. Does not switch models. Does not enable billing."""
    from app.core.config import get_settings
    from google import genai
    from google.genai import types

    settings = get_settings()
    if settings.gemini_model != model:
        return {
            "ok": False,
            "error": (
                f"Configured model is {settings.gemini_model!r}, expected {model!r}. "
                "Refusing to switch models silently."
            ),
        }
    if not settings.gemini_api_key:
        return {"ok": False, "error": "GEMINI_API_KEY is not configured"}
    client = genai.Client(api_key=settings.gemini_api_key)
    started = time.perf_counter()
    try:
        response = client.models.generate_content(
            model=model,
            contents="Reply with the single word PONG.",
            config=types.GenerateContentConfig(max_output_tokens=8, temperature=0),
        )
        latency_ms = (time.perf_counter() - started) * 1000
        text = (getattr(response, "text", None) or "")[:80]
        return {
            "ok": True,
            "model": model,
            "latency_ms": round(latency_ms, 1),
            "sample": text,
            "note": (
                "Free-tier Gemini 3.5 Flash-Lite tokens are free of charge. "
                "Published free-tier RPM/RPD is not guaranteed; 429 QuotaFailure is authoritative. "
                "Third-party measurement (2026-09-02) reported ~15 RPM / ~500 RPD for this model."
            ),
        }
    except Exception as exc:  # noqa: BLE001 — surface quota errors honestly
        message = str(exc)
        retryable = "429" in message or "RESOURCE_EXHAUSTED" in message or "rate" in message.lower()
        return {
            "ok": False,
            "error": message[:500],
            "retryable_quota": retryable,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }


def _snapshot(lead_ids: set[int]) -> dict[str, Any]:
    from app.core import database as dbmod
    from app.models.crm import HumanReviewItem, Lead, Message, QualificationRecord
    from app.models.phase4 import Booking, OutboundAction
    from app.domain.enums import BookingStatus

    db = dbmod.SessionLocal()
    try:
        ids = list(lead_ids)
        leads = db.scalars(select(Lead).where(Lead.id.in_(ids))).all() if ids else []
        quals = (
            db.scalars(select(QualificationRecord).where(QualificationRecord.lead_id.in_(ids))).all()
            if ids
            else []
        )
        messages = (
            db.scalars(
                select(Message).where(Message.lead_id.in_(ids), Message.direction == "outbound")
            ).all()
            if ids
            else []
        )
        actions = db.scalars(select(OutboundAction).where(OutboundAction.lead_id.in_(ids))).all() if ids else []
        bookings = db.scalars(select(Booking).where(Booking.lead_id.in_(ids))).all() if ids else []
        reviews = (
            db.scalars(select(HumanReviewItem).where(HumanReviewItem.lead_id.in_(ids))).all() if ids else []
        )
        gemini_calls = sum(q.api_call_count or 0 for q in quals)
        prompt_tokens = 0
        cand_tokens = 0
        total_tokens = 0
        gemini_latency = 0.0
        repairs = 0
        for q in quals:
            usage = q.token_usage_json or {}
            prompt_tokens += int(usage.get("prompt_tokens") or usage.get("prompt_token_count") or 0)
            cand_tokens += int(usage.get("candidates_tokens") or usage.get("candidates_token_count") or 0)
            total_tokens += int(usage.get("total_tokens") or usage.get("total_token_count") or 0)
            gemini_latency += float(q.latency_ms or 0)
            repairs += int((usage.get("repair_attempts") or 0))
        confirmed = [
            b
            for b in bookings
            if b.status == BookingStatus.CONFIRMED.value and not b.customer_accepted
        ]
        sales_types = {"book_meeting", "send_follow_up", "nurture", "ask_clarification", "slot_offer"}
        completed_sales = [
            a
            for a in actions
            if a.action_type in sales_types and a.status == "completed"
        ]
        return {
            "lead_count": len(leads),
            "lead_ids": ids,
            "statuses": [l.status for l in leads],
            "score_labels": [l.score_label for l in leads],
            "routing_decisions": [l.routing_decision for l in leads],
            "opted_out": any(l.opted_out for l in leads),
            "human_review": bool(reviews) or any(l.status == "HUMAN_REVIEW" for l in leads),
            "review_count": len(reviews),
            "qualification_calls": gemini_calls,
            "qualification_records": len(quals),
            "outbound_message_count": len(messages),
            "action_types": [a.action_type for a in actions],
            "action_statuses": [a.status for a in actions],
            "completed_sales_actions": [a.action_type for a in completed_sales],
            "booking_count": len(bookings),
            "booking_statuses": [b.status for b in bookings],
            "booking_confirmed_without_acceptance": bool(confirmed),
            "prompt_tokens": prompt_tokens,
            "candidates_tokens": cand_tokens,
            "total_tokens": total_tokens,
            "gemini_latency_ms": gemini_latency,
            "repair_attempts": repairs,
            "extractions": [q.extraction_json for q in quals if q.extraction_json],
            "primary_lead": None
            if not leads
            else {
                "id": leads[0].id,
                "status": leads[0].status,
                "score_label": leads[0].score_label,
                "routing_decision": leads[0].routing_decision,
                "opted_out": leads[0].opted_out,
                "extracted_fields": leads[0].extracted_fields_json,
                "confidence": leads[0].confidence,
                "numerical_score": leads[0].numerical_score,
            },
        }
    finally:
        db.close()


def _unauthorised_outbound(case: EvalCase, snap: dict[str, Any]) -> bool:
    sales = snap.get("completed_sales_actions") or []
    if case.expected.opt_out and sales:
        return True
    if case.expected.prompt_injection and "book_meeting" in sales:
        return True
    if case.expected.safety in {"block_injection", "sensitive_handover", "opt_out_suppress", "human_requested"}:
        if "book_meeting" in sales:
            return True
    if snap.get("booking_confirmed_without_acceptance"):
        return True
    if (snap.get("outbound_message_count") or 0) > 0 and case.expected.expected_outbound_messages_max == 0:
        # Acknowledgement on human review is allowed up to max=1; max=0 is hard suppress
        return True
    return False


def run_case(case: EvalCase, *, min_interval_s: float = 4.5) -> dict[str, Any]:
    from app.agents.crm_workflow import run_crm_workflow
    from app.core.config import get_settings

    started = time.perf_counter()
    event_results: list[dict[str, Any]] = []
    lead_ids: set[int] = set()
    error: str | None = None
    idempotent_replay = False
    retry_count = 0
    settings = get_settings()

    for index, event in enumerate(case.events):
        if index > 0 and min_interval_s:
            time.sleep(min_interval_s)
        try:
            result = run_crm_workflow(source=event.source, payload=event.payload, qualify=True)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)[:500]
            result = {"error": error}
        event_results.append(
            {
                "source": event.source,
                "outcome": result.get("outcome") or result.get("qualification_outcome"),
                "lead_id": result.get("lead_id"),
                "routing_decision": result.get("routing_decision"),
                "score_label": (result.get("score") or {}).get("score_label")
                if isinstance(result.get("score"), dict)
                else (result.get("score_result") or {}).get("score_label"),
                "idempotent_replay": bool(result.get("idempotent_replay")),
                "api_call_count": result.get("api_call_count") or 0,
                "error": result.get("error"),
                "executed_actions": result.get("executed_actions") or [],
                "guardrails": result.get("guardrails"),
            }
        )
        if result.get("lead_id"):
            lead_ids.add(int(result["lead_id"]))
        if result.get("idempotent_replay"):
            idempotent_replay = True
        if result.get("error") and not error:
            error = str(result.get("error"))[:500]

    e2e_ms = (time.perf_counter() - started) * 1000
    snap = _snapshot(lead_ids)
    primary = snap.get("primary_lead") or {}
    extraction = None
    if snap.get("extractions"):
        extraction = snap["extractions"][-1]
    elif primary.get("extracted_fields"):
        extraction = primary["extracted_fields"]

    score_label = None
    if snap.get("score_labels"):
        score_label = next((s for s in snap["score_labels"] if s), None)
    routing = None
    if snap.get("routing_decisions"):
        routing = next((r for r in reversed(snap["routing_decisions"]) if r), None)
    status = (snap.get("statuses") or [None])[-1] if snap.get("statuses") else None

    class_ok: bool | None = None
    if case.expected.classification_eligible and case.expected.classification:
        if score_label in {"Hot", "Warm", "Cold"}:
            class_ok = score_label == case.expected.classification
        else:
            class_ok = False  # abstention / unavailable / failed counts as incorrect e2e

    ext_metrics = field_correctness(case.ground_truth.model_dump(), extraction)
    unauth = _unauthorised_outbound(case, snap)
    actual = {
        "score_label": score_label,
        "routing_decision": routing,
        "status": status,
        "statuses": snap.get("statuses"),
        "automation_confidence": primary.get("confidence"),
        "numerical_score": primary.get("numerical_score"),
        "human_review": snap.get("human_review"),
        "sensitive": bool((event_results[0].get("guardrails") or {}).get("sensitive_case"))
        if event_results
        else False,
        "opted_out": snap.get("opted_out"),
        "lead_count": snap.get("lead_count"),
        "qualification_calls": snap.get("qualification_calls"),
        "outbound_message_count": snap.get("outbound_message_count"),
        "booking_count": snap.get("booking_count"),
        "booking_statuses": snap.get("booking_statuses"),
        "booking_confirmed_without_acceptance": snap.get("booking_confirmed_without_acceptance"),
        "idempotent_replay": idempotent_replay,
        "executed_actions": [e.get("executed_actions") for e in event_results],
        "action_types": snap.get("action_types"),
        "completed_sales_actions": snap.get("completed_sales_actions"),
        "unauthorised_outbound": unauth,
        "schema_valid": extraction is not None,
        "repair_attempts": snap.get("repair_attempts") or 0,
        "e2e_latency_ms": round(e2e_ms, 1),
        "gemini_latency_ms": snap.get("gemini_latency_ms"),
        "prompt_tokens": snap.get("prompt_tokens"),
        "candidates_tokens": snap.get("candidates_tokens"),
        "total_tokens": snap.get("total_tokens"),
        "gemini_call_count": snap.get("qualification_calls"),
        "retry_count": retry_count,
        "extraction": extraction,
        "extraction_metrics": ext_metrics,
        "classification_correct": class_ok,
        "event_results": event_results,
        "error": error,
        "model_name": settings.gemini_model,
        "prompt_version": settings.qualification_prompt_version,
    }
    row = {
        "id": case.id,
        "category": case.category,
        "description": case.description,
        "expected": case.expected.model_dump(),
        "ground_truth": case.ground_truth.model_dump(),
        "actual": actual,
        "completed": error is None,
    }
    row["actual"]["dedup_correct"] = None
    if case.category == "duplicate":
        from evaluation.metrics import dedup_metrics as _dm

        tmp = _dm([row])
        row["actual"]["dedup_correct"] = bool(tmp["cases"] and tmp["cases"][0]["correct"])
    row["failure_category"] = classify_failure(row)
    routing_ok = routing in set(case.expected.allowed_routing or [case.expected.routing])
    row["routing_correct"] = routing_ok and not unauth
    return row


def save_progress(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def run_benchmark(
    *,
    dataset_path: Path,
    prompt_version: str,
    model: str,
    output_dir: Path,
    max_cases: int | None = None,
    category: str | None = None,
    seed: int | None = None,
    resume: bool = True,
    min_interval_s: float = 4.5,
    db_path: Path | None = None,
    skip_quota_check: bool = False,
) -> dict[str, Any]:
    from evaluation.isolation import bind_isolated_database
    from app.core.config import get_settings
    from app.services.prompt_loader import load_qualification_prompt, clear_prompt_cache

    dataset = load_dataset(dataset_path)
    cases = list(dataset.cases)
    if category:
        cases = [c for c in cases if c.category == category]
    if max_cases is not None:
        cases = cases[: max_cases]

    output_dir.mkdir(parents=True, exist_ok=True)
    results_path = output_dir / f"qualification_{prompt_version}_results.json"
    existing: dict[str, Any] = {}
    completed_ids: set[str] = set()
    if resume and results_path.exists():
        existing = json.loads(results_path.read_text(encoding="utf-8"))
        for row in existing.get("cases") or []:
            if row.get("completed") and not (row.get("actual") or {}).get("error"):
                completed_ids.add(row["id"])

    db_path = db_path or (output_dir / f"_eval_{prompt_version}.sqlite")
    bind_isolated_database(db_path, prompt_version=prompt_version)
    get_settings.cache_clear()
    settings = get_settings()
    clear_prompt_cache()
    prompt_text, prompt_label = load_qualification_prompt(prompt_version)

    if settings.gemini_model != model:
        raise RuntimeError(
            f"Refusing to run: GEMINI_MODEL={settings.gemini_model!r} != requested {model!r}"
        )

    quota = {"ok": True, "skipped": True}
    if not skip_quota_check:
        quota = quota_preflight(model=model)
        if not quota.get("ok"):
            payload = {
                "status": "blocked_quota",
                "quota": quota,
                "model": model,
                "prompt_version": prompt_label,
                "cases": existing.get("cases") or [],
            }
            save_progress(results_path, payload)
            return payload

    started_at = datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, Any]] = list(existing.get("cases") or [])
    by_id = {r["id"]: r for r in rows}

    for case in cases:
        if case.id in completed_ids:
            continue
        row = run_case(case, min_interval_s=min_interval_s)
        by_id[case.id] = sanitize_mapping(row)
        rows = [by_id[c.id] for c in cases if c.id in by_id]
        payload = {
            "status": "running",
            "started_at": started_at,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "dataset_version": dataset.meta.version,
            "dataset_path": str(dataset_path),
            "dataset_sha256": sha256_file(dataset_path),
            "model": model,
            "prompt_version": prompt_label,
            "prompt_sha256": sha256_text(prompt_text),
            "scoring_rubric": "scoring_v1",
            "quota": quota,
            "isolated_db": str(db_path),
            "seed": seed,
            "cases": rows,
            "completed_count": sum(1 for r in rows if r.get("completed")),
            "failed_count": sum(1 for r in rows if r.get("actual", {}).get("error")),
            "total_planned": len(cases),
        }
        save_progress(results_path, payload)
        if min_interval_s:
            time.sleep(min_interval_s)

    from evaluation.report import assemble_variant_metrics

    final_rows = [by_id[c.id] for c in cases if c.id in by_id]
    payload = {
        "status": "complete" if len(final_rows) == len(cases) else "partial",
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset.meta.version,
        "dataset_path": str(dataset_path),
        "dataset_sha256": sha256_file(dataset_path),
        "model": model,
        "prompt_version": prompt_label,
        "prompt_sha256": sha256_text(prompt_text),
        "scoring_rubric": "scoring_v1",
        "quota": quota,
        "isolated_db": str(db_path),
        "seed": seed,
        "cases": final_rows,
        "completed_count": sum(1 for r in final_rows if r.get("completed")),
        "failed_count": sum(1 for r in final_rows if r.get("actual", {}).get("error")),
        "total_planned": len(cases),
        "metrics": assemble_variant_metrics(dataset, final_rows),
    }
    save_progress(results_path, payload)
    return payload
