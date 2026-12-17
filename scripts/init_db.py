"""Reproducible Phase 3 database initialisation.

Usage (from repo root):
  backend\\.venv\\Scripts\\python.exe scripts\\init_db.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.database import SCHEMA_VERSION, init_db  # noqa: E402
from app.core.config import get_settings  # noqa: E402


def main() -> None:
    settings = get_settings()
    print(f"Initialising/migrating schema (current target: {SCHEMA_VERSION})")
    print(f"Database: {settings.resolved_database_url()}")
    print("Safe additive migration — existing Phase 3 rows are preserved.")
    init_db()
    print("Done.")


if __name__ == "__main__":
    main()
