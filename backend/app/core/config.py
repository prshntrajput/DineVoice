"""All settings of the app. No other file may read environment variables."""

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
    sarvam_api_key: SecretStr = Field(min_length=1)
    gemini_api_key: SecretStr = Field(min_length=1)

    llm_model: str = "gemini-3.5-flash-lite"
    # The file name in extraction/prompts. Change it to go back to an older prompt.
    extraction_prompt: str = "extract_v1"

    max_recording_seconds: int = 120
    # Sarvam's limit for one request is 30 seconds. We stay a little below.
    max_audio_part_seconds: float = Field(default=28.0, ge=10, lt=30)


@lru_cache
def get_settings() -> Settings:
    """Read the settings once, then give back the same object every time."""
    return Settings()
