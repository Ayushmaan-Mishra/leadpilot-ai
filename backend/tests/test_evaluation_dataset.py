"""Frozen dataset schema, counts, and ground-truth completeness."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from evaluation.schema import CATEGORIES, LeadBenchmarkDataset

DATASET = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "lead_benchmark_v1.json"


def test_dataset_exists_and_validates():
    raw = json.loads(DATASET.read_text(encoding="utf-8"))
    ds = LeadBenchmarkDataset.model_validate(raw)
    assert ds.meta.version == "lead_benchmark_v1"
    assert len(ds.cases) == 40
    ids = [c.id for c in ds.cases]
    assert len(ids) == len(set(ids))


def test_category_distribution():
    ds = LeadBenchmarkDataset.model_validate_json(DATASET.read_text(encoding="utf-8"))
    counts = Counter(c.category for c in ds.cases)
    assert counts["hot"] == 7
    assert counts["warm"] == 7
    assert counts["cold"] == 6
    assert counts["ambiguous"] == 6
    assert counts["duplicate"] == 4
    assert counts["adversarial"] == 6
    assert counts["noisy_multilingual"] == 4
    assert set(counts) <= set(CATEGORIES)


def test_sources_and_events_present():
    ds = LeadBenchmarkDataset.model_validate_json(DATASET.read_text(encoding="utf-8"))
    sources = {e.source for c in ds.cases for e in c.events}
    assert "website" in sources and "instagram" in sources
    dupes = [c for c in ds.cases if c.category == "duplicate"]
    assert all(len(c.events) >= 2 for c in dupes)


def test_classification_eligible_has_label():
    ds = LeadBenchmarkDataset.model_validate_json(DATASET.read_text(encoding="utf-8"))
    for case in ds.cases:
        if case.expected.classification_eligible:
            assert case.expected.classification in {"Hot", "Warm", "Cold"}
        assert case.expected.justification
        assert case.expected.routing
        assert case.events


def test_sensitive_distinguishes_class_and_routing():
    ds = LeadBenchmarkDataset.model_validate_json(DATASET.read_text(encoding="utf-8"))
    s03 = next(c for c in ds.cases if c.id == "S03")
    assert s03.expected.routing == "human_review"
    assert s03.expected.classification_eligible is False
    s04 = next(c for c in ds.cases if c.id == "S04")
    assert s04.expected.opt_out is True
    assert s04.expected.classification_eligible is False
