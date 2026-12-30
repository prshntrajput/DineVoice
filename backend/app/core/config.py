"""All settings of the app. No other file may read environment variables."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        extra="ignore",
        # Without this, an error message would print our passwords into the logs.
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"

    # No default value = required. The app must not start without these.
    database_url: PostgresDsn = Field(repr=False)
    redis_url: RedisDsn = Field(repr=False)
    # Owner of the tables, only for migrations. The API and the worker must never get it.
    migration_database_url: PostgresDsn | None = Field(default=None, repr=False)
    # Only for finding stuck jobs. This user sees all restaurants, so the API must not get it.
    sweeper_database_url: PostgresDsn | None = Field(default=None, repr=False)
    s3_url: str
    s3_access_key: SecretStr = Field(min_length=1)
    s3_secret_key: SecretStr = Field(min_length=1)
    s3_bucket: str
    # AWS wants the real one here. For R2 it is "auto", and our local storage takes any.
    s3_region: str = "us-east-1"
    # Another bucket, for the daily copies of the database. Without it there are none.
    s3_backup_bucket: str | None = None
    sarvam_api_key: SecretStr = Field(min_length=1)
    gemini_api_key: SecretStr = Field(min_length=1)

    llm_model: str = "gemini-3.5-flash-lite"
    # A new model needs new vectors for all old points. The worker makes them by itself.
    embedding_model: str = "gemini-embedding-2"
    # About 80% of what Google allows for our key. The free tier allows 15.
    llm_calls_per_minute: int = Field(default=12, gt=0)
    # Google counts every text here, and not every call.
    embedding_texts_per_minute: int = Field(default=80, gt=0)
    # Sarvam allows 150 for the whole account.
    sarvam_calls_per_minute: int = Field(default=120, gt=0)
    # For each restaurant. After that, new feedback waits until tomorrow. About 500 feedbacks.
    max_rupees_per_day: Decimal = Field(default=Decimal(200), gt=0)
    # The file name in extraction/prompts. Change it to go back to an older prompt.
    extraction_prompt: str = "extract_v2"
    # The same for the weekly report, in reports/prompts.
    report_prompt: str = "report_v1"
    # And for the two steps of the assistant, in assistant/prompts.
    plan_prompt: str = "plan_v1"
    answer_prompt: str = "answer_v1"

    # A chat room in Slack or Discord that hears about problems. Whoever knows it can write there.
    alert_webhook_url: SecretStr | None = None

    # The address of our web app, as the browser shows it. Changes from other sites are refused.
    web_origin: str = "http://localhost:3000"

    # Tracing is off when these are empty.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_url: str = "https://cloud.langfuse.com"

    # One line for each AI call: tokens, time and cost. Never the customer's words.
    usage_file: Path = BACKEND_DIR / "usage.jsonl"

    # Far more than two minutes of browser audio needs.
    max_upload_bytes: int = 5 * 1024 * 1024
    max_recording_seconds: int = 120
    # Sarvam's limit for one request is 30 seconds. We stay a little below.
    max_audio_part_seconds: float = Field(default=28.0, ge=10, lt=30)


@lru_cache
def get_settings() -> Settings:
    """Read the settings once, then give back the same object every time."""
    return Settings()
