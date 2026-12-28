"""Our own errors. The rest of the code never sees an FFmpeg or Sarvam error.

The class says what to do next. The code says what went wrong.
"""


class AppError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class BadAudio(AppError):
    """The recording can't be used. Trying again gives the same result."""


class TemporaryProviderError(AppError):
    """An outside service has a problem now. Try again later."""


class PermanentProviderError(AppError):
    """An outside service refused our call. Trying again does not help."""
