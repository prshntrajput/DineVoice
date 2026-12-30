"""What all routes share: a number for each request, and one shape for all errors."""

import logging
import math
import re
import time
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import (
    AppError,
    BadInput,
    Conflict,
    FileTooBig,
    NotAllowed,
    NotAudio,
    NotFound,
    NotLoggedIn,
    NotPaired,
    OwnLimitReached,
    TemporaryProviderError,
    TooManyRequests,
)
from app.core.logs import add_to_log_context, start_log_context

logger = logging.getLogger(__name__)

# The biggest honest one is a corrected feedback with all its quotes, and it is far smaller.
MAX_JSON_BYTES = 100_000
UPLOAD_PATH = "/api/v1/feedback"
# Something asks these every few seconds. A line for each good answer would only hide the others.
HEALTH_PATHS = "/api/v1/health/"

# Only here an error gets an HTTP number. The services don't know about HTTP.
ANSWERS: dict[type[AppError], tuple[int, str]] = {
    NotPaired: (401, "This tablet is not connected to a restaurant."),
    NotLoggedIn: (401, "Please log in."),
    NotAllowed: (403, "You are not allowed to do this."),
    NotFound: (404, "We can't find this."),
    Conflict: (409, "Someone else was faster. Please load it again."),
    FileTooBig: (413, "The recording is too big."),
    NotAudio: (415, "This is not an audio file we can use."),
    BadInput: (422, "The request is not complete or has a wrong value."),
    TooManyRequests: (429, "Please wait a little."),
    # Must be above its parent class, because the first one that fits is used.
    OwnLimitReached: (429, "The AI has done enough for now."),
    TemporaryProviderError: (503, "Please try again in a moment."),
}


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorAnswer(BaseModel):
    error: ErrorDetail


def error_answer(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = request.state.request_id
    add_to_log_context(code=code)  # log_request writes it
    detail = ErrorDetail(code=code, message=message, request_id=request_id)
    return JSONResponse(ErrorAnswer(error=detail).model_dump(), status_code=status)


async def follow_request(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """The same number is in our answer and in our logs, so we can find one failed request."""
    request.state.request_id = uuid4().hex
    start_log_context(request_id=request.state.request_id)
    started = time.perf_counter()
    status = 500  # it stays like this if an error flies through that nobody planned for
    try:
        response = await call_next(request)
        status = response.status_code
    finally:
        log_request(request, status, time.perf_counter() - started)
    response.headers["X-Request-ID"] = request.state.request_id
    # Answers hold customers' words. No browser or proxy may keep a copy after the logout.
    response.headers["Cache-Control"] = "no-store"
    return response


def log_request(request: Request, status: int, seconds: float) -> None:
    if status < 400 and request.url.path.startswith(HEALTH_PATHS):
        return
    # The path as we wrote it in the code, like "/feedback/{feedback_id}". Never the real
    # address: after the "?" there can be anything.
    route = request.scope.get("route")
    feedback_id = request.path_params.get("feedback_id")
    if feedback_id:
        add_to_log_context(feedback_id=feedback_id)
    logger.log(
        logging.ERROR if status >= 500 else logging.INFO,
        "request",
        extra={
            "method": request.method,
            "path": getattr(route, "path", "unknown"),
            "status": status,
            "duration_ms": round(seconds * 1000),
        },
    )


class SmallRequests:
    """Stops a request that is too big while it still arrives, also without a login.

    The upload is not checked here. It has its own limit, and reads nothing before it knows the
    tablet.
    """

    def __init__(self, app: ASGIApp, max_bytes: int, not_for: str) -> None:
        self._app = app
        self._max_bytes = max_bytes
        self._not_for = not_for

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/") == self._not_for:
            return await self._app(scope, receive, send)
        received = 0

        async def count_and_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                raise HTTPException(413)
            return message

        await self._app(scope, count_and_receive, send)


async def on_app_error(request: Request, error: Exception) -> JSONResponse:
    for error_class, (status, message) in ANSWERS.items():
        if isinstance(error, error_class):
            answer = error_answer(request, status, error.code, message)
            if isinstance(error, TooManyRequests | OwnLimitReached) and error.retry_after:
                answer.headers["Retry-After"] = str(math.ceil(error.retry_after))
            return answer
    raise error  # nobody planned for this one, so it is a 500


async def on_http_error(request: Request, error: Exception) -> JSONResponse:
    """Errors of the framework, for example 404 for an unknown URL."""
    status = error.status_code if isinstance(error, HTTPException) else 500
    message = HTTPStatus(status).phrase
    return error_answer(request, status, re.sub(r"\W+", "_", message.lower()), message)


async def on_wrong_input(request: Request, error: Exception) -> JSONResponse:
    return error_answer(request, 422, "bad_input", ANSWERS[BadInput][1])


async def on_unknown_error(request: Request, error: Exception) -> JSONResponse:
    """Never show details to the outside. They are in the server log."""
    logger.error("unknown_error", exc_info=error)
    return error_answer(request, 500, "server_error", "Something went wrong on our side.")


def set_up_api(app: FastAPI) -> None:
    app.add_middleware(SmallRequests, max_bytes=MAX_JSON_BYTES, not_for=UPLOAD_PATH)
    app.middleware("http")(follow_request)
    app.add_exception_handler(AppError, on_app_error)
    app.add_exception_handler(HTTPException, on_http_error)
    app.add_exception_handler(RequestValidationError, on_wrong_input)
    app.add_exception_handler(Exception, on_unknown_error)
