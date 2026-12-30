"""The logs help us to find a problem, and never tell what a customer said."""

import logging

import pytest

from app.core.logs import add_to_log_context, from_log_context, start_log_context
from tests.conftest import Logs

ours = logging.getLogger("app.somewhere")
package = logging.getLogger("some_package.client")
SECRET = "the biryani was बेकार"


def test_a_line_has_the_ids_of_its_request(logs: Logs) -> None:
    start_log_context(request_id="r1")
    add_to_log_context(restaurant_id="cafe")
    ours.info("feedback_read", extra={"status": "done", "attempt": 2})
    start_log_context(request_id="r2")  # the next request does not know the last restaurant
    ours.info("feedback_read")

    first, second = logs.of("feedback_read")
    assert first.pop("time").endswith("+00:00")
    assert first == {
        "level": "INFO",
        "event": "feedback_read",
        "request_id": "r1",
        "restaurant_id": "cafe",
        "status": "done",
        "attempt": 2,
    }
    assert "restaurant_id" not in second
    assert from_log_context("request_id") == "r2"


def test_packages_can_not_write_customer_words(logs: Logs) -> None:
    package.warning("could not send %s", SECRET)
    package.warning(f"could not send {SECRET}")
    with_values, ready_made = logs.of("package_message")
    assert with_values["pattern"] == "could not send %s"
    assert "pattern" not in ready_made
    assert ready_made["place"].startswith("test_logs.py:")
    assert "biryani" not in logs.text


def test_an_error_shows_its_way_and_not_its_text(logs: Logs) -> None:
    def break_down() -> None:
        try:
            raise ValueError(SECRET)
        except ValueError as error:
            raise RuntimeError(SECRET) from error

    try:
        break_down()
    except RuntimeError:
        ours.exception("something_broke")
        package.exception("Exception: %s", SECRET)

    (line,) = logs.of("something_broke")
    assert (line["error"], line["caused_by"]) == ("RuntimeError", "ValueError")
    assert line["places"][-1].endswith("break_down")
    assert "biryani" not in logs.text


def test_one_event_is_always_one_line(logs: Logs) -> None:
    """Otherwise a made-up name could look like a second line."""
    ours.info("event", extra={"reason": 'a"\n{"event": "fake"}'})
    assert len(logs.text.splitlines()) == 1
    assert not logs.of("fake")


@pytest.mark.parametrize("name", ["uvicorn", "uvicorn.error", "uvicorn.access", "taskiq"])
def test_the_programs_around_us_use_our_lines_too(name: str) -> None:
    import app.main  # noqa: F401 - it sets up the logs

    assert logging.getLogger(name).propagate
    assert not logging.getLogger(name).handlers
    assert not logging.getLogger(name).isEnabledFor(logging.INFO)  # not one line for each visit
