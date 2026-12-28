import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app


def test_live_answers_ok() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_app_does_not_start_without_a_needed_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL")

    # "with" runs the start-up code of the app, so the error comes here.
    with pytest.raises(ValidationError, match="database_url"), TestClient(app):
        pass
