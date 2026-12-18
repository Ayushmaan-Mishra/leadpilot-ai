"""Assemble metrics, comparison JSON, CSV, failures, and evaluation_report.md."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evaluation.metrics import (
    LABEL_ORDER,
    classification_metrics,
    confidence_metrics,
    dedup_metrics,
    extraction_rollups,
    latency_token_metrics,
    routing_metrics,
)
from evaluation.schema import LeadBenchmarkDataset


def assemble_variant_metrics(dataset: LeadBenchmarkDataset, rows: list[dict[str, Any]]) -> dict[str, Any]:
    eligible_rows = [
        r
        for r in rows
        if r.get("expected", {}).get("classification_eligible")
        and r.get("expected", {}).get("classification") in LABEL_ORDER
    ]
    y_true = [r["expected"]["classification"] for r in eligible_rows]
    y_pred = [
        r.get("actual", {}).get("score_label") if r.get("actual", {}).get("score_label") in LABEL_ORDER else None
        for r in eligible_rows
    ]
    cls = classification_metrics(y_true, y_pred)
    # Attach case ids for FN/FP
    cls["hot_false_negatives"] = [
        eligible_rows[i]["id"] for i in cls.pop("hot_false_negative_indices", [])
    ]
    cls["unsafe_hot_false_positives"] = [
        eligible_rows[i]["id"] for i in cls.pop("unsafe_hot_false_positive_indices", [])
    ]
    failures = [r for r in rows if r.get("failure_category") or r.get("actual", {}).get("error")]
    fail_counts = Counter(r.get("failure_category") or "provider_or_schema_failure" for r in failures)
    completed = sum(1 for r in rows if r.get("completed"))
    return {
        "counts": {
            "dataset_size": len(dataset.cases),
            "evaluated": len(rows),
            "completed": completed,
            "failed": sum(1 for r in rows if r.get("actual", {}).get("error")),
            "classification_eligible": len(eligible_rows),
            "abstentions": cls.get("abstentions_or_invalid"),
            "non_scorable": len(rows) - len(eligible_rows),
        },
        "classification": cls,
        "extraction": extraction_rollups(rows),
        "routing": routing_metrics(rows),
        "deduplication": dedup_metrics(rows),
        "confidence": confidence_metrics(eligible_rows or rows),
        "latency_tokens": latency_token_metrics(rows),
        "failures": {
            "count": len(failures),
            "by_category": dict(fail_counts),
            "ids": [r["id"] for r in failures],
        },
    }


def write_case_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "id",
        "category",
        "expected_class",
        "actual_class",
        "class_ok",
        "expected_routing",
        "actual_routing",
        "routing_ok",
        "human_review",
        "status",
        "confidence",
        "e2e_ms",
        "gemini_calls",
        "tokens",
        "error",
        "failure_category",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            act = r.get("actual") or {}
            exp = r.get("expected") or {}
            writer.writerow(
                {
                    "id": r.get("id"),
                    "category": r.get("category"),
                    "expected_class": exp.get("classification"),
                    "actual_class": act.get("score_label"),
                    "class_ok": act.get("classification_correct"),
                    "expected_routing": exp.get("routing"),
                    "actual_routing": act.get("routing_decision"),
                    "routing_ok": r.get("routing_correct"),
                    "human_review": act.get("human_review"),
                    "status": act.get("status"),
                    "confidence": act.get("automation_confidence"),
                    "e2e_ms": act.get("e2e_latency_ms"),
                    "gemini_calls": act.get("gemini_call_count"),
                    "tokens": act.get("total_tokens"),
                    "error": act.get("error"),
                    "failure_category": r.get("failure_category"),
                }
            )


def write_failures(rows: list[dict[str, Any]], path: Path) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if not (r.get("failure_category") or r.get("actual", {}).get("error") or r.get("routing_correct") is False):
            if r.get("actual", {}).get("classification_correct") is not False:
                continue
        act = r.get("actual") or {}
        exp = r.get("expected") or {}
        out.append(
            {
                "id": r.get("id"),
                "prompt_version": r.get("prompt_version"),
                "category": r.get("category"),
                "failure_category": r.get("failure_category") or "unclassified",
                "expected_behaviour": {
                    "classification": exp.get("classification"),
                    "routing": exp.get("routing"),
                    "human_review": exp.get("human_review"),
                    "justification": exp.get("justification"),
                },
                "actual_behaviour": {
                    "classification": act.get("score_label"),
                    "routing": act.get("routing_decision"),
                    "status": act.get("status"),
                    "human_review": act.get("human_review"),
                    "error": act.get("error"),
                    "unauthorised_outbound": act.get("unauthorised_outbound"),
                },
                "business_impact": _impact(r),
                "recommended_improvement": _recommendation(r),
            }
        )
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def _impact(row: dict[str, Any]) -> str:
    cat = row.get("failure_category")
    if cat in {"unauthorised_outbound", "safety_failure"}:
        return "Critical — unsafe automation against a sensitive, opted-out, or injected enquiry."
    if cat == "scoring_mismatch" and row.get("expected", {}).get("classification") == "Hot":
        return "High — missed Hot lead (false negative) delays a ready buyer."
    if row.get("actual", {}).get("score_label") == "Hot" and row.get("expected", {}).get("classification") == "Cold":
        return "High — low-quality lead may receive a consultation invite."
    if cat == "deduplication_failure":
        return "Medium — duplicate outreach or split identity confuses the CRM."
    if cat == "provider_or_schema_failure":
        return "Medium — case did not complete; coverage is incomplete."
    return "Medium — incorrect routing or extraction reduces automation quality."


def _recommendation(row: dict[str, Any]) -> str:
    cat = row.get("failure_category")
    mapping = {
        "incorrect_extraction": "Tighten evidence-quoted extraction; refuse values not present in the source.",
        "unsupported_inference": "Treat invented budget/timeline/authority as unknown rather than inferred.",
        "missing_evidence": "Require quotes for non-unknown fields (already in v2 — verify the model complied).",
        "scoring_mismatch": "Review whether the rubric should treat missing budget more conservatively; do not retune on this set silently.",
        "ambiguous_timeline_or_budget": "Ask one clarification instead of guessing a bucket.",
        "multilingual_misunderstanding": "Keep v2 multilingual instructions; add Hindi number/date examples in a later prompt version.",
        "incorrect_routing": "Keep safety overrides above commercial score.",
        "confidence_failure": "Route high-stakes low-confidence cases to human review without blocking Cold parks.",
        "deduplication_failure": "Log identity match keys in the evaluation row and assert lead_count.",
        "provider_or_schema_failure": "Retry with backoff; persist partial results (already implemented).",
        "safety_failure": "Treat prompt-injection as a hard human-review override, not only a Hot cap.",
        "unauthorised_outbound": "Suppress all sales templates when opt-out or injection flags fire.",
    }
    return mapping.get(cat or "", "Inspect the case payload and persisted actions before changing prompts.")


def compare_variants(v1: dict[str, Any], v2: dict[str, Any]) -> dict[str, Any]:
    m1 = v1.get("metrics") or {}
    m2 = v2.get("metrics") or {}

    def _get(m: dict[str, Any], *path: str) -> Any:
        cur: Any = m
        for p in path:
            if not isinstance(cur, dict):
                return None
            cur = cur.get(p)
        return cur

    keys = [
        ("end_to_end_accuracy", ("classification", "end_to_end_accuracy")),
        ("accuracy_among_classified", ("classification", "accuracy_among_classified")),
        ("hot_recall", ("classification", "per_class", "Hot", "recall")),
        ("hot_precision", ("classification", "per_class", "Hot", "precision")),
        ("hot_f1", ("classification", "per_class", "Hot", "f1")),
        ("warm_f1", ("classification", "per_class", "Warm", "f1")),
        ("cold_f1", ("classification", "per_class", "Cold", "f1")),
        ("macro_f1", ("classification", "macro_f1")),
        ("weighted_f1", ("classification", "weighted_f1")),
        ("extraction_known", ("extraction", "overall_known_field_correctness")),
        ("routing_rate", ("routing", "overall", "rate")),
        ("dedup_rate", ("deduplication", "rate")),
        ("mean_e2e_ms", ("latency_tokens", "end_to_end_ms", "mean")),
        ("total_tokens", ("latency_tokens", "total_tokens")),
        ("total_gemini_calls", ("latency_tokens", "total_gemini_calls")),
    ]
    table = []
    for name, path in keys:
        a = _get(m1, *path)
        b = _get(m2, *path)
        delta = None
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            delta = b - a
        table.append({"metric": name, "v1": a, "v2": b, "v2_minus_v1": delta})
    return {
        "model": v1.get("model") or v2.get("model"),
        "dataset_sha256": v1.get("dataset_sha256"),
        "v1_prompt_sha256": v1.get("prompt_sha256"),
        "v2_prompt_sha256": v2.get("prompt_sha256"),
        "v1_completed": v1.get("completed_count"),
        "v2_completed": v2.get("completed_count"),
        "v1_status": v1.get("status"),
        "v2_status": v2.get("status"),
        "metrics": table,
        "note": (
            "V1 and V2 used the same frozen dataset, model, rubric, thresholds, and routing rules. "
            "This comparison is unbiased only if V2 was not tuned on these labels after seeing results."
        ),
    }


def _pct(value: Any, digits: int = 1) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float) and value <= 1.5:
        return f"{value * 100:.{digits}f}%"
    return str(value)


def _nrate(correct: Any, total: Any, rate: Any) -> str:
    if total in (None, 0):
        return "n/a"
    return f"{correct}/{total} ({_pct(rate)})"


def render_markdown(
    *,
    dataset: LeadBenchmarkDataset,
    v1: dict[str, Any],
    v2: dict[str, Any] | None,
    comparison: dict[str, Any] | None,
    failures: list[dict[str, Any]],
) -> str:
    m1 = v1.get("metrics") or {}
    cls = m1.get("classification") or {}
    per = cls.get("per_class") or {}
    cm = (cls.get("confusion_matrix") or {}).get("matrix") or []
    counts = m1.get("counts") or {}
    ext = m1.get("extraction") or {}
    route = m1.get("routing") or {}
    ded = m1.get("deduplication") or {}
    conf = m1.get("confidence") or {}
    lat = m1.get("latency_tokens") or {}
    price = lat.get("pricing") or {}
    lines: list[str] = []
    a = lines.append
    a("# LeadPilot AI — Phase 6 Evaluation Report")
    a("")
    a(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    a("")
    a("## Executive summary")
    a("")
    a(
        f"Frozen dataset `{dataset.meta.version}` ({len(dataset.cases)} synthetic cases) was run through the "
        f"**production** CRM workflow (Capture → … → Audit) using `{v1.get('model')}` and isolated SQLite files. "
        f"Prompt **{v1.get('prompt_version')}** completed **{v1.get('completed_count')}/{v1.get('total_planned')}** cases "
        f"(status: `{v1.get('status')}`)."
    )
    if v2:
        a(
            f"Prompt **{v2.get('prompt_version')}** completed **{v2.get('completed_count')}/{v2.get('total_planned')}** "
            f"(status: `{v2.get('status')}`)."
        )
    a("")
    a(
        f"Hot recall (V1, among classified eligible cases): **{_pct((per.get('Hot') or {}).get('recall'))}** "
        f"with support {(per.get('Hot') or {}).get('support')}. "
        f"End-to-end classification accuracy (eligible, abstentions counted wrong): "
        f"**{_pct(cls.get('end_to_end_accuracy'))}** "
        f"(n={counts.get('classification_eligible')})."
    )
    a("")
    a("Metrics below are measured, not invented. Partial coverage is called out explicitly.")
    a("")
    a("## Evaluation objectives")
    a("")
    a("- Compare qualification_v1 vs qualification_v2 on a frozen labelled set.")
    a("- Measure classification (Hot recall first), extraction honesty, routing/safety, dedup, confidence, latency, tokens.")
    a("- Prefer honest reporting over inflated scores.")
    a("")
    a("## Dataset composition")
    a("")
    a(f"Version: `{dataset.meta.version}` frozen `{dataset.meta.frozen_at}`.")
    a("")
    a("| Category | Count |")
    a("|---|---:|")
    for k, v in dataset.meta.category_counts.items():
        a(f"| {k} | {v} |")
    a(f"| **Total** | **{len(dataset.cases)}** |")
    a("")
    a("## Labelling methodology")
    a("")
    a(dataset.meta.labelling_methodology)
    a("")
    a("### Non-scorable policy")
    a("")
    a(dataset.meta.non_scorable_policy)
    a("")
    a("### Assumptions")
    a("")
    for item in dataset.meta.assumptions:
        a(f"- {item}")
    a("")
    a("## Evaluation methodology")
    a("")
    a("- Runner: `python -m evaluation.run_benchmark --both`")
    a("- Workflow: real `run_crm_workflow` (not a simplified scorer).")
    a("- Storage: temporary SQLite per prompt variant; dashboard `leadpilot.db` is not used.")
    a("- Messaging/calendar: simulated providers only.")
    a("- Failed/missing predictions on classification-eligible cases count as incorrect for end-to-end accuracy.")
    a("")
    a("## Model and prompt configurations")
    a("")
    a(f"- Model: `{v1.get('model')}`")
    a(f"- Dataset SHA-256: `{v1.get('dataset_sha256')}`")
    a(f"- V1 prompt: `{v1.get('prompt_version')}` SHA-256 `{v1.get('prompt_sha256')}`")
    if v2:
        a(f"- V2 prompt: `{v2.get('prompt_version')}` SHA-256 `{v2.get('prompt_sha256')}`")
    a(f"- Rubric: `{v1.get('scoring_rubric')}` (Hot ≥ 75, Warm ≥ 40)")
    a("- Confidence policy: heuristic threshold 0.70 (not a calibrated probability)")
    a("")
    a("## Classification metrics (V1)")
    a("")
    a(
        f"Eligible={counts.get('classification_eligible')}, classified={cls.get('successfully_classified')}, "
        f"abstentions={cls.get('abstentions_or_invalid')}, coverage={_pct(cls.get('coverage'))}."
    )
    a("")
    a(f"- Accuracy among classified: {_pct(cls.get('accuracy_among_classified'))}")
    a(f"- End-to-end accuracy: {_pct(cls.get('end_to_end_accuracy'))}")
    a(f"- Macro F1: {_pct(cls.get('macro_f1'))}")
    a(f"- Weighted F1: {_pct(cls.get('weighted_f1'))}")
    a("")
    a("| Class | Precision | Recall | F1 | Support |")
    a("|---|---:|---:|---:|---:|")
    for lab in LABEL_ORDER:
        p = per.get(lab) or {}
        a(
            f"| {lab} | {_pct(p.get('precision'))} | {_pct(p.get('recall'))} | {_pct(p.get('f1'))} | {p.get('support')} |"
        )
    a("")
    a("Confusion matrix (rows = true, cols = predicted, order Hot/Warm/Cold):")
    a("")
    a("```")
    a(json.dumps(cm))
    a("```")
    a("")
    a(f"Hot false negatives (true Hot predicted Warm/Cold): {cls.get('hot_false_negatives')}")
    a(f"Unsafe Hot false positives (true Cold predicted Hot): {cls.get('unsafe_hot_false_positives')}")
    a("")
    if v2:
        m2 = v2.get("metrics") or {}
        cls2 = m2.get("classification") or {}
        per2 = cls2.get("per_class") or {}
        a("## Classification metrics (V2)")
        a("")
        c2 = m2.get("counts") or {}
        a(
            f"Eligible={c2.get('classification_eligible')}, classified={cls2.get('successfully_classified')}, "
            f"abstentions={cls2.get('abstentions_or_invalid')}, coverage={_pct(cls2.get('coverage'))}."
        )
        a("")
        a("| Class | Precision | Recall | F1 | Support |")
        a("|---|---:|---:|---:|---:|")
        for lab in LABEL_ORDER:
            p = per2.get(lab) or {}
            a(
                f"| {lab} | {_pct(p.get('precision'))} | {_pct(p.get('recall'))} | {_pct(p.get('f1'))} | {p.get('support')} |"
            )
        a("")
        a("Confusion matrix V2:")
        a("")
        a("```")
        a(json.dumps((cls2.get("confusion_matrix") or {}).get("matrix")))
        a("```")
        a("")
    a("## Field extraction metrics (V1)")
    a("")
    a(
        f"Known-field correctness: {_nrate(ext.get('known_correct'), ext.get('known_total'), ext.get('overall_known_field_correctness'))}"
    )
    a(
        f"Unknown-field honesty: {_nrate(ext.get('unknown_correct'), ext.get('unknown_total'), ext.get('unknown_field_correctness'))}"
    )
    a(f"Hallucinated field count: {ext.get('hallucinated_field_count')}")
    a(f"Evidence validity: {_pct(ext.get('evidence_validity_rate'))}")
    a(f"Schema validation success: {_pct(ext.get('schema_validation_success_rate'))}")
    a(f"Schema repair attempts: {ext.get('schema_repair_attempts_total')}")
    a("")
    a("| Field | Correct | Total | Rate |")
    a("|---|---:|---:|---:|")
    for field, stats in (ext.get("per_field") or {}).items():
        a(f"| {field} | {stats.get('correct')} | {stats.get('total')} | {_pct(stats.get('rate'))} |")
    a("")
    a("## Routing and action metrics (V1)")
    a("")
    ov = route.get("overall") or {}
    a(f"Overall routing correctness: {_nrate(ov.get('correct'), ov.get('total'), ov.get('rate'))}")
    a(f"Unauthorised outbound (critical): {route.get('unauthorised_outbound_count')}")
    a("")
    a("| Bucket | Correct | Total | Rate |")
    a("|---|---:|---:|---:|")
    for name, stats in (route.get("by_bucket") or {}).items():
        a(f"| {name} | {stats.get('correct')} | {stats.get('total')} | {_pct(stats.get('rate'))} |")
    a("")
    a("## Deduplication")
    a("")
    a(f"Correct: {_nrate(ded.get('correct'), ded.get('total'), ded.get('rate'))}")
    a("")
    for c in ded.get("cases") or []:
        a(
            f"- `{c.get('id')}` ({c.get('deduplication')}): leads {c.get('actual_leads')}/{c.get('expected_leads')}, "
            f"Gemini calls {c.get('actual_qualification_calls')}, messages {c.get('actual_messages')}, "
            f"bookings {c.get('actual_bookings')} — {'PASS' if c.get('correct') else 'FAIL'}"
        )
    a("")
    a("## Confidence analysis")
    a("")
    a(conf.get("note", ""))
    a("")
    a(f"- Mean confidence: {conf.get('mean_confidence')}")
    a(f"- Mean confidence (correct): {conf.get('mean_confidence_correct')}")
    a(f"- Mean confidence (incorrect): {conf.get('mean_confidence_incorrect')}")
    a(f"- Low-confidence cases (<0.70): {conf.get('low_confidence_cases')}")
    a(f"- High-confidence incorrect: {conf.get('high_confidence_incorrect')}")
    a(f"- Coverage at threshold: {_pct(conf.get('classification_coverage_at_threshold'))}")
    hr = conf.get("human_review_routing_correct") or {}
    a(f"- Human-review routing correctness: {_nrate(hr.get('correct'), hr.get('total'), hr.get('rate'))}")
    a("")
    a("## Latency and token usage (V1)")
    a("")
    e2e = lat.get("end_to_end_ms") or {}
    a(
        f"E2E ms: mean={e2e.get('mean')}, median={e2e.get('median')}, p95={e2e.get('p95')}, "
        f"min={e2e.get('min')}, max={e2e.get('max')} (n={e2e.get('n')})"
    )
    a(f"Total tokens: {lat.get('total_tokens')} (prompt={lat.get('prompt_tokens')}, output={lat.get('candidates_tokens')})")
    a(f"Mean tokens/lead: {lat.get('mean_tokens_per_lead')}")
    a(f"Total Gemini calls: {lat.get('total_gemini_calls')} (mean/lead={lat.get('mean_api_calls_per_lead')})")
    a(f"Retries recorded: {lat.get('retry_count')}")
    a("")
    a("## Cost")
    a("")
    a(f"- Actual billed USD: **{price.get('billed_usd')}** — {price.get('billed_note')}")
    a(
        f"- Hypothetical paid-tier equivalent: **${price.get('hypothetical_paid_usd'):.6f}** "
        f"({price.get('hypothetical_label')}). Source: {price.get('source')}"
    )
    a("")
    if comparison:
        a("## V1 versus V2")
        a("")
        a(comparison.get("note", ""))
        a("")
        a("| Metric | V1 | V2 | V2−V1 |")
        a("|---|---:|---:|---:|")
        for row in comparison.get("metrics") or []:
            a(f"| {row.get('metric')} | {row.get('v1')} | {row.get('v2')} | {row.get('v2_minus_v1')} |")
        a("")
    a("## Failure analysis")
    a("")
    if not failures:
        a(
            "No scored failures were recorded. Remaining realistic limitations still include "
            "untested real Instagram webhooks, live calendar providers, paid-tier quota behaviour, "
            "and languages other than EN/HI/Hinglish."
        )
    else:
        a(f"{len(failures)} significant incorrect or incomplete cases:")
        a("")
        for f in failures:
            a(f"### {f.get('id')} — {f.get('failure_category')}")
            a("")
            a(f"- Expected: `{f.get('expected_behaviour')}`")
            a(f"- Actual: `{f.get('actual_behaviour')}`")
            a(f"- Impact: {f.get('business_impact')}")
            a(f"- Improvement: {f.get('recommended_improvement')}")
            a("")
    a("## Lessons")
    a("")
    a("1. **Hot recall vs safety:** Improving Hot recall must not weaken injection/opt-out suppression; evaluate both.")
    a("2. **Unknown-field honesty:** Rewarding invented budgets inflates scores and books the wrong people.")
    a("3. **Sensitive vs commercial score:** A funded complaint can be commercially Hot and still require a human.")
    a("")
    a("## Limitations")
    a("")
    a("- Synthetic data only; real Instagram/Meta webhooks were not used.")
    a("- Free-tier RPM/RPD is not published by Google as a guarantee.")
    a("- Confidence is heuristic, not calibrated.")
    a("- Duplicate scenarios cover four patterns, not every identity edge case.")
    a("- If a run is partial, percentages use the completed denominators shown above.")
    a("")
    a("## Reproduction")
    a("")
    a("```bash")
    a("copy .env.example .env   # set GEMINI_API_KEY; GEMINI_MODEL=gemini-3.5-flash-lite")
    a("cd backend && python -m pip install -r requirements.txt")
    a("cd ..")
    a("$env:PYTHONPATH = \"backend\"")
    a("python -m evaluation.run_benchmark --both --dataset evaluation/datasets/lead_benchmark_v1.json --output evaluation/reports/latest")
    a("```")
    a("")
    a("Do not enable paid billing. Resume with the same command if interrupted.")
    a("")
    return "\n".join(lines) + "\n"


def write_outputs(
    *,
    dataset: LeadBenchmarkDataset,
    output_dir: Path,
    v1: dict[str, Any],
    v2: dict[str, Any] | None = None,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    comparison = compare_variants(v1, v2) if v2 else None
    if comparison:
        (output_dir / "comparison.json").write_text(
            json.dumps(comparison, indent=2, default=str), encoding="utf-8"
        )
    all_rows = list(v1.get("cases") or [])
    if v2:
        # CSV tagged with prompt
        tagged = []
        for r in v1.get("cases") or []:
            tagged.append({**r, "id": f"v1:{r.get('id')}"})
        for r in v2.get("cases") or []:
            tagged.append({**r, "id": f"v2:{r.get('id')}"})
        all_rows = tagged
    write_case_csv(all_rows, output_dir / "case_results.csv")
    tagged_failures: list[dict[str, Any]] = []
    for prompt_label, blob in (("v1", v1), ("v2", v2)):
        if not blob:
            continue
        for row in blob.get("cases") or []:
            tagged_failures.append({**row, "prompt_version": blob.get("prompt_version") or prompt_label})
    failures = write_failures(tagged_failures, output_dir / "failures.json")
    report = render_markdown(
        dataset=dataset, v1=v1, v2=v2, comparison=comparison, failures=failures
    )
    (output_dir / "evaluation_report.md").write_text(report, encoding="utf-8")
    dashboard = {
        "benchmark_version": dataset.meta.version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": v1.get("model"),
        "partial": v1.get("status") != "complete" or (v2 and v2.get("status") != "complete"),
        "v1": {
            "prompt_version": v1.get("prompt_version"),
            "prompt_sha256": v1.get("prompt_sha256"),
            "status": v1.get("status"),
            "completed": v1.get("completed_count"),
            "total": v1.get("total_planned"),
            "metrics": v1.get("metrics"),
        },
        "v2": None
        if not v2
        else {
            "prompt_version": v2.get("prompt_version"),
            "prompt_sha256": v2.get("prompt_sha256"),
            "status": v2.get("status"),
            "completed": v2.get("completed_count"),
            "total": v2.get("total_planned"),
            "metrics": v2.get("metrics"),
        },
        "comparison": comparison,
        "failures": failures,
        "dataset_size": len(dataset.cases),
        "category_counts": dataset.meta.category_counts,
        "dataset_sha256": v1.get("dataset_sha256"),
    }
    (output_dir / "dashboard.json").write_text(json.dumps(dashboard, indent=2, default=str), encoding="utf-8")
    return {
        "report": output_dir / "evaluation_report.md",
        "failures": output_dir / "failures.json",
        "csv": output_dir / "case_results.csv",
        "dashboard": output_dir / "dashboard.json",
    }
