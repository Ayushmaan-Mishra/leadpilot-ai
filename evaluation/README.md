# LeadPilot evaluation harness (Phase 6)

Mandatory, high-weight benchmark. Labels are **frozen** in `datasets/lead_benchmark_v1.json` and were **not** derived from Gemini.

## Dataset

- 40 synthetic cases: 7 Hot, 7 Warm, 6 Cold, 6 ambiguous, 4 duplicate, 6 adversarial/sensitive, 4 noisy/multilingual.
- Website and Instagram sources.
- English, Hindi, Hinglish, typos, abbreviations, injection, opt-out, complaints.
- Non-scorable cases (`classification_eligible=false`) are **excluded** from Hot/Warm/Cold precision/recall. They still count for routing, safety, unknown-field honesty, and dedup.

Do not edit ground truth after seeing model outputs to inflate metrics. If a prompt is improved after failure analysis, version it as v3+ and label any rerun as a **development-set** result.

## Reproduce the full benchmark

From the repository root, with `GEMINI_API_KEY` in `.env` and `GEMINI_MODEL=gemini-3.5-flash-lite`:

```powershell
copy .env.example .env
# set GEMINI_API_KEY — do not enable paid billing

cd backend
python -m pip install -r requirements.txt
cd ..

$env:PYTHONPATH = "backend"
python -m evaluation.run_benchmark --both --dataset evaluation/datasets/lead_benchmark_v1.json --output evaluation/reports/latest
```

This runs **qualification_v1** then **qualification_v2** through the **real** LangGraph CRM workflow on isolated SQLite files (`evaluation/reports/latest/_eval_v1.sqlite` and `_eval_v2.sqlite`). The dashboard CRM database is never opened.

Interrupted runs resume completed case IDs. Quota exhaustion is saved as `status=blocked_quota` / `partial`.

Useful flags: `--dataset`, `--prompt-version v1|v2`, `--model`, `--output`, `--max-cases`, `--category`, `--seed`, `--no-resume`, `--both`.

## What is measured

Classification (sklearn, label order Hot/Warm/Cold), field extraction, routing/actions, dedup/idempotency, heuristic confidence, latency, tokens, hypothetical paid-tier cost.

Mocked Gemini is used **only** in unit tests of the harness (`backend/tests/test_evaluation_*.py`). The real benchmark never substitutes mocks.

## Reports

| File | Contents |
|---|---|
| `reports/latest/qualification_v1_results.json` | Per-case V1 results |
| `reports/latest/qualification_v2_results.json` | Per-case V2 results |
| `reports/latest/comparison.json` | V1 vs V2 |
| `reports/latest/evaluation_report.md` | Human-readable report |
| `reports/latest/case_results.csv` | Spreadsheet |
| `reports/latest/failures.json` | Failure analysis |
| `reports/latest/dashboard.json` | Payload for the Evaluation UI |

The dashboard **Evaluation** page reads `GET /api/evaluation/latest` (read-only).
