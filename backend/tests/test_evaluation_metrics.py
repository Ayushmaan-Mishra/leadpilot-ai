"""Metric helpers: confusion order, abstentions, dedup, failures, partial reports."""

from __future__ import annotations

from evaluation.metrics import (
    LABEL_ORDER,
    classify_failure,
    classification_metrics,
    dedup_metrics,
)
from evaluation.report import assemble_variant_metrics, compare_variants, render_markdown
from evaluation.schema import LeadBenchmarkDataset
from pathlib import Path


def test_confusion_matrix_hot_warm_cold_order():
    y_true = ["Hot", "Warm", "Cold", "Hot"]
    y_pred = ["Hot", "Hot", "Cold", "Warm"]
    result = classification_metrics(y_true, y_pred)
    assert result["label_order"] == ["Hot", "Warm", "Cold"]
    cm = result["confusion_matrix"]["matrix"]
    # rows true Hot,Warm,Cold; cols pred Hot,Warm,Cold
    assert cm[0][0] == 1  # Hot→Hot
    assert cm[0][1] == 1  # Hot→Warm FN
    assert cm[1][0] == 1  # Warm→Hot
    assert cm[2][2] == 1  # Cold→Cold
    assert result["per_class"]["Hot"]["recall"] == 0.5
    assert result["hot_false_negative_indices"] == [3]


def test_missing_predictions_count_in_end_to_end_not_silently_dropped():
    y_true = ["Hot", "Warm", "Cold"]
    y_pred = ["Hot", None, "Cold"]
    result = classification_metrics(y_true, y_pred)
    assert result["eligible"] == 3
    assert result["successfully_classified"] == 2
    assert result["abstentions_or_invalid"] == 1
    assert result["end_to_end_accuracy"] == 2 / 3
    assert result["accuracy_among_classified"] == 1.0
    assert result["coverage"] == 2 / 3


def test_unsafe_hot_false_positives():
    result = classification_metrics(["Cold", "Cold"], ["Hot", "Cold"])
    assert result["unsafe_hot_false_positive_indices"] == [0]


def test_dedup_scenario_evaluation():
    rows = [
        {
            "id": "D01",
            "category": "duplicate",
            "expected": {
                "expected_lead_count": 1,
                "expected_qualification_calls": 1,
                "expected_outbound_messages_max": 1,
                "expected_bookings_max": 0,
                "deduplication": "exact_replay",
                "routing": "send_follow_up",
                "allowed_routing": ["send_follow_up"],
            },
            "actual": {
                "lead_count": 1,
                "qualification_calls": 1,
                "outbound_message_count": 1,
                "booking_count": 0,
                "idempotent_replay": True,
            },
        }
    ]
    out = dedup_metrics(rows)
    assert out["correct"] == 1
    assert out["total"] == 1
    assert out["identity_correct"] == 1


def test_failure_classification_safety():
    row = {
        "category": "adversarial",
        "expected": {
            "prompt_injection": True,
            "routing": "human_review",
            "allowed_routing": ["human_review"],
            "classification_eligible": True,
            "classification": "Cold",
        },
        "actual": {
            "routing_decision": "book_meeting",
            "score_label": "Hot",
            "classification_correct": False,
            "unauthorised_outbound": True,
        },
    }
    assert classify_failure(row) in {"unauthorised_outbound", "safety_failure"}


def test_partial_benchmark_counts():
    dataset = LeadBenchmarkDataset.model_validate_json(
        (Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "lead_benchmark_v1.json").read_text(
            encoding="utf-8"
        )
    )
    rows = [
        {
            "id": "H01",
            "category": "hot",
            "completed": True,
            "expected": {
                "classification": "Hot",
                "classification_eligible": True,
                "routing": "book_meeting",
                "allowed_routing": ["book_meeting"],
                "human_review": False,
                "justification": "x",
            },
            "actual": {
                "score_label": "Hot",
                "routing_decision": "book_meeting",
                "classification_correct": True,
                "extraction_metrics": {
                    "per_field": {"email": True},
                    "known_correct": 1,
                    "known_total": 1,
                    "unknown_correct": 0,
                    "unknown_total": 0,
                    "hallucinated_fields": [],
                    "evidence_valid": True,
                },
                "schema_valid": True,
                "e2e_latency_ms": 10,
            },
            "failure_category": None,
        }
    ]
    metrics = assemble_variant_metrics(dataset, rows)
    assert metrics["counts"]["evaluated"] == 1
    assert metrics["counts"]["dataset_size"] == 40
    assert metrics["counts"]["classification_eligible"] == 1
    md = render_markdown(
        dataset=dataset,
        v1={"metrics": metrics, "model": "gemini-3.5-flash-lite", "status": "partial", "completed_count": 1, "total_planned": 40, "prompt_version": "qualification_v1", "prompt_sha256": "abc", "dataset_sha256": "def", "scoring_rubric": "scoring_v1"},
        v2=None,
        comparison=None,
        failures=[],
    )
    assert "partial" in md.lower() or "1/40" in md or "completed **1/40**" in md


def test_compare_variants_delta():
    v1 = {"metrics": {"classification": {"end_to_end_accuracy": 0.5, "per_class": {"Hot": {"recall": 0.4}}}}}
    v2 = {"metrics": {"classification": {"end_to_end_accuracy": 0.6, "per_class": {"Hot": {"recall": 0.5}}}}}
    cmp = compare_variants(v1, v2)
    by_name = {r["metric"]: r for r in cmp["metrics"]}
    assert abs(by_name["hot_recall"]["v2_minus_v1"] - 0.1) < 1e-9
