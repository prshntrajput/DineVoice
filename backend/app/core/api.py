"""What all routes share: a number for each request, and one shape for all errors."""

import logging
import re
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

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
    TemporaryProviderError,
    TooManyRequests,
)

logger = logging.getLogger(__name__)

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
    if status >= 500:
        # Only the code. The text of an error could hold a customer's words.
        logger.error("status=%s code=%s request_id=%s", status, code, request_id)
    detail = ErrorDetail(code=code, message=message, request_id=request_id)
    return JSONResponse(ErrorAnswer(error=detail).model_dump(), status_code=status)


async def add_request_id(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """The same number is in our answer and in our logs, so we can find one failed request."""
    request.state.request_id = uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    # Answers hold customers' words. No browser or proxy may keep a copy after the logout.
    response.headers["Cache-Control"] = "no-store"
    return response


async def on_app_error(request: Request, error: Exception) -> JSONResponse:
    for error_class, (status, message) in ANSWERS.items():
        if isinstance(error, error_class):
            answer = error_answer(request, status, error.code, message)
            if isinstance(error, TooManyRequests):
                answer.headers["Retry-After"] = str(error.retry_after)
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
    return error_answer(request, 500, "server_error", "Something went wrong on our side.")


def set_up_api(app: FastAPI) -> None:
    app.middleware("http")(add_request_id)
    app.add_exception_handler(AppError, on_app_error)
    app.add_exception_handler(HTTPException, on_http_error)
    app.add_exception_handler(RequestValidationError, on_wrong_input)
    app.add_exception_handler(Exception, on_unknown_error)
