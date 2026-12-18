"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ → project root (CRM for Prewise)
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_provider: str = "gemini"
    database_url: str = "sqlite:///./leadpilot.db"
    demo_mode: bool = True
    app_name: str = "LeadPilot AI"
    app_version: str = "0.6.0"

    # Gemini / LLM controls
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    llm_max_repair_attempts: int = 2
    llm_request_limit_per_minute: int = 20
    qualification_prompt_version: str = "v1"
    max_clarifying_questions: int = 2

    # Scoring / confidence (Phase 3)
    scoring_rubric_version: str = "scoring_v1"
    hot_score_min: float = 75
    warm_score_min: float = 40
    automation_confidence_threshold: float = 0.70
    error_max_retries: int = 3

    # Phase 4 messaging / booking
    business_timezone: str = "Asia/Kolkata"
    consultation_duration_minutes: int = 30
    clarification_expiry_hours: float = 24.0
    max_outreach_per_24h: int = 3
    max_warm_followups_per_24h: int = 1
    max_transactional_replies_per_24h: int = 5
    action_max_retries: int = 3
    simulated_delivery_fail_rate: float = 0.0
    slot_hold_minutes: int = 30
    calendar_days_ahead: int = 10

    def resolved_database_url(self) -> str:
        """Resolve relative SQLite paths against the project root."""
        url = self.database_url
        prefix = "sqlite:///"
        if url.startswith(prefix) and not url.startswith("sqlite:////"):
            raw_path = url[len(prefix) :]
            if raw_path.startswith("./"):
                db_path = (PROJECT_ROOT / raw_path[2:]).resolve()
                return f"sqlite:///{db_path.as_posix()}"
        return url

    @property
    def prompts_dir(self) -> Path:
        return PROJECT_ROOT / "prompts"


@lru_cache
def get_settings() -> Settings:
    return Settings()
