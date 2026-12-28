"""Speech to text with Sarvam (https://docs.sarvam.ai)."""

import asyncio
from pathlib import Path

import httpx
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from app.core.errors import AppError, PermanentProviderError, TemporaryProviderError
from app.providers.interfaces import Transcript

MAX_WAIT_SECONDS = 60.0

growing_wait = wait_random_exponential(multiplier=1, max=20)


def is_temporary(error: BaseException) -> bool:
    if isinstance(error, ApiError):
        return error.status_code in {408, 429, 500, 502, 503, 504}
    return isinstance(error, httpx.TransportError)


def wait_time(state: RetryCallState) -> float:
    """Wait as long as Sarvam asks. If it does not say, wait longer after each failure."""
    error = state.outcome.exception() if state.outcome else None
    if isinstance(error, ApiError):
        headers = {name.lower(): value for name, value in (error.headers or {}).items()}
        seconds = headers.get("retry-after", "")
        if seconds.isdecimal():
            return min(float(seconds), MAX_WAIT_SECONDS)
    return growing_wait(state)


def to_our_error(error: ApiError | httpx.TransportError) -> AppError:
    status = error.status_code if isinstance(error, ApiError) else None
    if status in {401, 403}:
        return PermanentProviderError("stt_auth")
    if status == 402:
        return TemporaryProviderError("stt_no_credits")
    if status is not None and 400 <= status < 500 and not is_temporary(error):
        return PermanentProviderError("stt_bad_audio")
    return TemporaryProviderError("stt_unavailable")


class SarvamSpeechToText:
    def __init__(self, client: AsyncSarvamAI) -> None:
        self._client = client

    async def transcribe(self, parts: list[Path], keyterms: list[str]) -> Transcript:
        try:
            results = [await self._transcribe_part(part, keyterms) for part in parts]
        except (ApiError, httpx.TransportError) as error:
            raise to_our_error(error) from error

        spoken = [result for result in results if result.text]
        if not spoken:
            return Transcript(text="")
        # The language comes from the first part where someone speaks.
        return spoken[0].model_copy(update={"text": " ".join(result.text for result in spoken)})

    @retry(
        retry=retry_if_exception(is_temporary),
        stop=stop_after_attempt(3),
        wait=wait_time,
        reraise=True,
    )
    async def _transcribe_part(self, part: Path, keyterms: list[str]) -> Transcript:
        sound = await asyncio.to_thread(part.read_bytes)
        response = await self._client.speech_to_text.transcribe(
            file=(part.name, sound, "audio/wav"),
            model="saaras:v4",
            mode="codemix",
            language_code="unknown",
            keyterms=keyterms or None,
            # The package also retries by itself. Two retry systems make too many calls.
            request_options={"max_retries": 0, "timeout_in_seconds": 60},
        )
        return Transcript(
            text=response.transcript.strip(),
            language_code=response.language_code,
            language_probability=response.language_probability,
        )
