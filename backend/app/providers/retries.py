"""Quick retries for outside services: at most 3 tries, with a longer wait each time."""

from collections.abc import Callable
from typing import Any, TypeVar

from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

# "The same function type goes in and comes out", so mypy still knows what the function returns.
Function = TypeVar("Function", bound=Callable[..., Any])

MAX_TRIES = 3
MAX_WAIT_SECONDS = 60.0

growing_wait = wait_random_exponential(multiplier=1, max=20)


def quick_retry(
    is_temporary: Callable[[BaseException], bool],
    asked_wait: Callable[[BaseException], float | None],
) -> Callable[[Function], Function]:
    """Make a decorator that runs a function again when `is_temporary` says it can help.

    `asked_wait` reads how long the service asks us to wait, if it says so.
    """

    def wait(state: RetryCallState) -> float:
        error = state.outcome.exception() if state.outcome else None
        seconds = asked_wait(error) if error else None
        if seconds is None:
            return growing_wait(state)
        return min(seconds, MAX_WAIT_SECONDS)

    return retry(
        retry=retry_if_exception(is_temporary),
        stop=stop_after_attempt(MAX_TRIES),
        wait=wait,
        reraise=True,
    )
