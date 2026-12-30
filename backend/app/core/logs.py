"""One line of JSON for each event. IDs, numbers and codes, but never what a customer said.

    logger.info("feedback_finished", extra={"attempt": 1, "status": "done"})

    {"time": "...", "level": "INFO", "event": "feedback_finished", "request_id": "...",
     "restaurant_id": "...", "feedback_id": "...", "attempt": 1, "status": "done"}

The IDs come from the context: the request or the job says once who it works for, and every line
after that has it. So one ID finds everything that happened to one feedback.
"""

import json
import logging
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

# Everything that Python itself puts on a log record. What is left comes from "extra".
ALWAYS_THERE = {*vars(logging.makeLogRecord({})), "message", "asctime"}
MAX_PLACES = 15

# Each request and each job has its own dict. All its functions share it, so what one of them
# learns ("this is restaurant X") is also in the lines of the others.
context: ContextVar[dict[str, object] | None] = ContextVar("log_context", default=None)


def start_log_context(**fields: object) -> None:
    """A new request or job starts, and forgets the one before."""
    context.set(dict(fields))


def add_to_log_context(**fields: object) -> None:
    current = context.get()
    if current is not None:
        current.update(fields)


def from_log_context(name: str) -> object:
    return (context.get() or {}).get(name)


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
        }
        if is_ours(record):
            line["event"] = record.getMessage()
        else:
            line |= about_a_package(record)
        line |= context.get() or {}
        line |= {name: value for name, value in vars(record).items() if name not in ALWAYS_THERE}
        if record.exc_info and record.exc_info[1]:
            line |= about_an_error(record.exc_info[1])
        return json.dumps(line, ensure_ascii=False, default=str)


def is_ours(record: logging.LogRecord) -> bool:
    return record.name.split(".")[0] == "app"


def about_a_package(record: logging.LogRecord) -> dict[str, object]:
    """Other packages may put anything into their messages, also a prompt with a customer's words.
    So we write only where the message comes from, and its pattern without the values."""
    line: dict[str, object] = {
        "event": "package_message",
        "logger": record.name,
        "place": f"{record.filename}:{record.lineno}",
    }
    if record.args and isinstance(record.msg, str):
        line["pattern"] = record.msg
    return line


def about_an_error(error: BaseException) -> dict[str, object]:
    """The type and the way through the code. The text of an error can hold customer words."""
    places = [
        f"{Path(place.filename).name}:{place.lineno} {place.name}"
        for place in traceback.extract_tb(error.__traceback__)
    ]
    line: dict[str, object] = {"error": type(error).__name__, "places": places[-MAX_PLACES:]}
    if error.__cause__:
        line["caused_by"] = type(error.__cause__).__name__
    return line


def set_up_logs() -> None:
    """Call it once when a program starts. Docker collects what we write here."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLines())
    logging.basicConfig(handlers=[handler], level=logging.WARNING, force=True)
    logging.getLogger("app").setLevel(logging.INFO)
    # These two bring their own handlers and levels.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "taskiq"):
        package = logging.getLogger(name)
        package.handlers.clear()
        package.propagate = True
        package.setLevel(logging.WARNING)
