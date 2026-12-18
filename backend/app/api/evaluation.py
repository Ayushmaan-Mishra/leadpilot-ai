"""Read-only evaluation report API. Serves frozen benchmark artifacts, never secrets."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.core.config import PROJECT_ROOT

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])

REPORT_DIR = PROJECT_ROOT / "evaluation" / "reports" / "latest"
ALLOWED_FILES = {
    "dashboard": "dashboard.json",
    "comparison": "comparison.json",
    "failures": "failures.json",
    "v1": "qualification_v1_results.json",
    "v2": "qualification_v2_results.json",
}


def _read_json(name: str) -> dict[str, Any] | list[Any]:
    filename = ALLOWED_FILES[name]
    path = REPORT_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Evaluation artifact {filename} not found")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/latest")
def evaluation_latest(variant: str | None = Query(default=None, description="v1 or v2")) -> dict[str, Any]:
    dashboard_path = REPORT_DIR / "dashboard.json"
    if not dashboard_path.exists():
        return {
            "available": False,
            "message": "No evaluation/reports/latest/dashboard.json yet. Run python -m evaluation.run_benchmark --both",
        }
    data = json.loads(dashboard_path.read_text(encoding="utf-8"))
    if variant in {"v1", "v2"}:
        selected = data.get(variant)
        return {
            "available": True,
            "benchmark_version": data.get("benchmark_version"),
            "generated_at": data.get("generated_at"),
            "model": data.get("model"),
            "partial": data.get("partial"),
            "dataset_size": data.get("dataset_size"),
            "category_counts": data.get("category_counts"),
            "dataset_sha256": data.get("dataset_sha256"),
            "selected_variant": variant,
            "variant": selected,
            "comparison": data.get("comparison"),
            "failures": data.get("failures"),
        }
    return {"available": True, **data}


@router.get("/report")
def evaluation_report_markdown() -> dict[str, Any]:
    path = REPORT_DIR / "evaluation_report.md"
    if not path.exists():
        raise HTTPException(status_code=404, detail="evaluation_report.md not found")
    return {"path": str(path.as_posix()), "markdown": path.read_text(encoding="utf-8")}
