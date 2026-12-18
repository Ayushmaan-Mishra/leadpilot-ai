"""Harness resume, isolation, and evaluation API — mocked Gemini only."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from evaluation.isolation import bind_isolated_database
from evaluation.runner import save_progress
from evaluation.schema import LeadBenchmarkDataset

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]


def test_database_isolation_does_not_use_dashboard_file(tmp_path):
    isolated = tmp_path / "eval.sqlite"
    url = bind_isolated_database(isolated, prompt_version="v1")
    assert isolated.as_posix() in url.replace("\\", "/") or isolated.name in url
    assert "leadpilot.db" not in url
    from app.core import database as dbmod
    from app.models.crm import Lead
    from app.services.crm import utcnow

    db = dbmod.SessionLocal()
    try:
        db.add(
            Lead(
                public_id="eval-iso-1",
                primary_source="website",
                sources_json=["website"],
                status="NEW",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.commit()
        assert db.query(Lead).count() == 1
    finally:
        db.close()
    dashboard = ROOT / "leadpilot.db"
    # Isolation must not require or reset the dashboard file
    assert isolated.exists()


def test_resume_skips_completed_cases(tmp_path):
    from evaluation.runner import run_benchmark

    dataset_path = ROOT / "evaluation" / "datasets" / "lead_benchmark_v1.json"
    out = tmp_path / "out"
    out.mkdir()
    ds = LeadBenchmarkDataset.model_validate_json(dataset_path.read_text(encoding="utf-8"))
    first = ds.cases[0]
    save_progress(
        out / "qualification_v1_results.json",
        {
            "status": "partial",
            "cases": [
                {
                    "id": first.id,
                    "category": first.category,
                    "completed": True,
                    "actual": {"score_label": "Hot", "routing_decision": "book_meeting"},
                    "expected": first.expected.model_dump(),
                }
            ],
        },
    )
    calls: list[str] = []

    def fake_run_case(case, **kwargs):
        calls.append(case.id)
        return {
            "id": case.id,
            "category": case.category,
            "completed": True,
            "expected": case.expected.model_dump(),
            "actual": {"score_label": None, "error": None, "classification_correct": None},
            "failure_category": None,
        }

    class S:
        gemini_model = "gemini-3.5-flash-lite"
        qualification_prompt_version = "v1"

    settings_obj = S()
    mock_settings = MagicMock(return_value=settings_obj)
    mock_settings.cache_clear = MagicMock()

    with (
        patch("evaluation.runner.run_case", side_effect=fake_run_case),
        patch("evaluation.isolation.bind_isolated_database", return_value="sqlite:///:memory:"),
        patch("app.core.config.get_settings", mock_settings),
        patch("app.services.prompt_loader.load_qualification_prompt", return_value=("prompt", "qualification_v1")),
        patch("app.services.prompt_loader.clear_prompt_cache"),
        patch("evaluation.runner.sha256_file", return_value="abc"),
        patch("evaluation.runner.sha256_text", return_value="def"),
    ):
        payload = run_benchmark(
            dataset_path=dataset_path,
            prompt_version="v1",
            model="gemini-3.5-flash-lite",
            output_dir=out,
            max_cases=2,
            resume=True,
            min_interval_s=0,
            skip_quota_check=True,
            db_path=tmp_path / "x.sqlite",
        )
    assert first.id not in calls
    assert payload["completed_count"] >= 1


def test_evaluation_api_unavailable():
    from app.api import evaluation as evmod

    missing = Path("/nonexistent/dashboard.json")
    original = evmod.REPORT_DIR
    evmod.REPORT_DIR = missing.parent
    try:
        res = client.get("/api/evaluation/latest")
        assert res.status_code == 200
        body = res.json()
        assert body["available"] is False
    finally:
        evmod.REPORT_DIR = original


def test_evaluation_api_reads_dashboard(tmp_path):
    from app.api import evaluation as evmod

    (tmp_path / "dashboard.json").write_text(
        json.dumps(
            {
                "benchmark_version": "lead_benchmark_v1",
                "model": "gemini-3.5-flash-lite",
                "partial": True,
                "dataset_size": 40,
                "v1": {"prompt_version": "qualification_v1", "completed": 2, "metrics": {}},
                "v2": None,
                "failures": [],
            }
        ),
        encoding="utf-8",
    )
    original = evmod.REPORT_DIR
    evmod.REPORT_DIR = tmp_path
    try:
        res = client.get("/api/evaluation/latest?variant=v1")
        assert res.status_code == 200
        body = res.json()
        assert body["available"] is True
        assert body["benchmark_version"] == "lead_benchmark_v1"
        assert body["variant"]["prompt_version"] == "qualification_v1"
        assert "GEMINI_API_KEY" not in json.dumps(body)
    finally:
        evmod.REPORT_DIR = original
