"""Quick retries for outside services: at most 3 tries, with a longer wait each time.

If a service asks for a long wait, for example because a daily limit is used up, we stop at
once. Asking again after a minute can't work, and the job has to come back later.
"""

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
    """Make a decorator that runs a function again after a temporary error.

    `asked_wait` reads how long the service asks us to wait, if it says so.
    """

    def can_help(error: BaseException) -> bool:
        return is_temporary(error) and (asked_wait(error) or 0) <= MAX_WAIT_SECONDS

    def wait(state: RetryCallState) -> float:
        error = state.outcome.exception() if state.outcome else None
        seconds = asked_wait(error) if error else None
        return growing_wait(state) if seconds is None else seconds

    return retry(
        retry=retry_if_exception(can_help),
        stop=stop_after_attempt(MAX_TRIES),
        wait=wait,
        reraise=True,
    )
