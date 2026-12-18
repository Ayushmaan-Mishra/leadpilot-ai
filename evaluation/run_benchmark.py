"""CLI: run the frozen lead benchmark through the real CRM workflow.

Reproduction (from the repository root, with GEMINI_API_KEY in .env):

    $env:PYTHONPATH = "backend"
    python -m evaluation.run_benchmark --both

Never uses the dashboard CRM database. Never sends real messages.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Isolate DB before importing application modules.
DEFAULT_OUTPUT = ROOT / "evaluation" / "reports" / "latest"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(DEFAULT_OUTPUT / '_eval_bootstrap.sqlite').as_posix()}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LeadPilot Phase 6 evaluation harness")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=ROOT / "evaluation" / "datasets" / "lead_benchmark_v1.json",
    )
    parser.add_argument("--prompt-version", default="v1", choices=["v1", "v2"])
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--max-cases", type=int, default=None)
    parser.add_argument("--category", default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--both", action="store_true", help="Run v1 then v2 then write comparison.")
    parser.add_argument("--skip-quota-check", action="store_true")
    parser.add_argument("--min-interval-s", type=float, default=4.5, help="Delay between Gemini-using cases (free-tier RPM).")
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Recompute metrics and markdown from saved JSON without calling Gemini.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    from evaluation.runner import load_dataset, run_benchmark
    from evaluation.report import assemble_variant_metrics, write_outputs
    import json

    if args.report_only:
        dataset = load_dataset(args.dataset)
        v1_path = args.output / "qualification_v1_results.json"
        v2_path = args.output / "qualification_v2_results.json"
        v1 = json.loads(v1_path.read_text(encoding="utf-8")) if v1_path.exists() else None
        v2 = json.loads(v2_path.read_text(encoding="utf-8")) if v2_path.exists() else None
        if v1:
            v1["metrics"] = assemble_variant_metrics(dataset, v1.get("cases") or [])
            v1_path.write_text(json.dumps(v1, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        if v2:
            v2["metrics"] = assemble_variant_metrics(dataset, v2.get("cases") or [])
            v2_path.write_text(json.dumps(v2, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        if v1:
            paths = write_outputs(dataset=dataset, output_dir=args.output, v1=v1, v2=v2)
            print("Recomputed", {k: str(p) for k, p in paths.items()})
        return 0

    versions = ["v1", "v2"] if args.both else [args.prompt_version]
    results = {}
    for version in versions:
        print(f"=== Running qualification_{version} on {args.dataset} ===")
        payload = run_benchmark(
            dataset_path=args.dataset,
            prompt_version=version,
            model=args.model,
            output_dir=args.output,
            max_cases=args.max_cases,
            category=args.category,
            seed=args.seed,
            resume=not args.no_resume,
            min_interval_s=args.min_interval_s,
            db_path=args.output / f"_eval_{version}.sqlite",
            skip_quota_check=args.skip_quota_check,
        )
        results[version] = payload
        print(
            f"  status={payload.get('status')} completed={payload.get('completed_count')}/"
            f"{payload.get('total_planned')} failed={payload.get('failed_count')}"
        )
        if payload.get("status") == "blocked_quota":
            print("  Quota blocked. Partial results saved. Re-run the same command to resume.")
            break

    dataset = load_dataset(args.dataset)
    v1 = results.get("v1")
    v2 = results.get("v2")
    if v1:
        paths = write_outputs(dataset=dataset, output_dir=args.output, v1=v1, v2=v2)
        print("Wrote", {k: str(p) for k, p in paths.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
