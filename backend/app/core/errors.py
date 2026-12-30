"""Our own errors. The rest of the code never sees an FFmpeg or Sarvam error.

The class says what to do next. The code says what went wrong.
"""


class AppError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NotPaired(AppError):
    """We don't know this tablet, or the owner removed it."""


class NotLoggedIn(AppError):
    """No login, an old one, or a user who was switched off."""


class NotAllowed(AppError):
    """We know who is asking, but they may not do this."""


class TooManyRequests(AppError):
    """More requests than we allow in this time."""

    def __init__(self, code: str, retry_after: int) -> None:
        super().__init__(code)
        self.retry_after = retry_after


class NotFound(AppError):
    """It does not exist, or it belongs to another restaurant. We never say which one."""


class Conflict(AppError):
    """Someone else already changed it."""


class BadInput(AppError):
    """The request is missing something or has a wrong value."""


class FileTooBig(AppError):
    """The upload is bigger than we accept."""


class NotAudio(AppError):
    """The first bytes of the file don't belong to any audio type we accept."""


class BadAudio(AppError):
    """The recording can't be used. Trying again gives the same result."""


class TemporaryProviderError(AppError):
    """An outside service has a problem now. Try again later."""

    def __init__(self, code: str, retry_after: float | None = None) -> None:
        super().__init__(code)
        # Wait at least this many seconds, if we know it. Often the service itself tells us.
        self.retry_after = retry_after


class OwnLimitReached(TemporaryProviderError):
    """Nothing is broken. We stop ourselves, so that it does not get too fast or too expensive."""

    def __init__(self, code: str, retry_after: float) -> None:
        super().__init__(code, retry_after)


class PermanentProviderError(AppError):
    """An outside service refused our call. Trying again does not help."""
