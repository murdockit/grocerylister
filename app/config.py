from __future__ import annotations

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Kroger
    kroger_client_id: str = ""
    kroger_client_secret: str = ""
    kroger_redirect_uri: str = ""
    kroger_location_id: str = ""
    kroger_api_base: str = "https://api.kroger.com/v1"
    mock_kroger: bool = False

    # Gemini (deal scoring LLM — see app/llm.py)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"

    # SMTP
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    notify_email: str = ""

    # App
    app_base_url: str = "http://localhost:8080"
    app_secret: str = "dev-insecure-secret-change-me"
    database_url: str = "sqlite:////data/app.db"
    tz: str = "America/New_York"

    # Pipeline tuning
    deal_score_threshold: int = 60
    auto_check_threshold: int = 80
    draft_expiry_days: int = 5
    max_deals_scored: int = 150
    schedule_cron_day_of_week: str = "wed"
    schedule_cron_hour: int = 7
    schedule_cron_minute: int = 0
    scheduler_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
