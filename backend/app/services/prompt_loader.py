"""Load versioned prompt packs from the project prompts/ directory."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.core.config import PROJECT_ROOT, get_settings


class PromptNotFoundError(FileNotFoundError):
    pass


def prompts_dir() -> Path:
    return get_settings().prompts_dir if get_settings() else PROJECT_ROOT / "prompts"


@lru_cache(maxsize=16)
def load_prompt(name: str) -> str:
    path = prompts_dir() / name
    if not path.exists():
        raise PromptNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8")


def load_qualification_prompt(version: str | None = None) -> tuple[str, str]:
    """Return (prompt_text, prompt_version_label)."""
    ver = (version or get_settings().qualification_prompt_version or "v1").lower().lstrip("v")
    if ver not in {"1", "2"}:
        ver = "1"
    label = f"v{ver}"
    text = load_prompt(f"qualification_{label}.md")
    return text, f"qualification_{label}"


def clear_prompt_cache() -> None:
    load_prompt.cache_clear()
