import pytest
from pydantic import ValidationError

from app.core.config import get_settings


def test_reads_settings_from_environment() -> None:
    settings = get_settings()

    assert settings.app_env == "test"
    assert settings.redis_url.host == "localhost"


@pytest.mark.parametrize("name", ["DATABASE_URL", "REDIS_URL", "SARVAM_API_KEY", "GEMINI_API_KEY"])
def test_missing_setting_is_an_error(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(name)

    with pytest.raises(ValidationError, match=name.lower()):
        get_settings()


def test_wrong_url_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "mysql://localhost/test")

    with pytest.raises(ValidationError, match="database_url"):
        get_settings()


def test_password_is_never_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "secret-pw" not in repr(get_settings())
    assert "secret-key" not in repr(get_settings())

    get_settings.cache_clear()
    monkeypatch.delenv("REDIS_URL")
    with pytest.raises(ValidationError) as error:
        get_settings()
    assert "secret-pw" not in str(error.value)
