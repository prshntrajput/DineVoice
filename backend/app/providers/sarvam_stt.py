"""Speech to text with Sarvam (https://docs.sarvam.ai)."""

import asyncio
from pathlib import Path

import httpx
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from app.core.errors import AppError, PermanentProviderError, TemporaryProviderError
from app.core.pace import NoPace, Pace
from app.providers.interfaces import Transcript
from app.providers.retries import quick_retry


def is_temporary(error: BaseException) -> bool:
    if isinstance(error, ApiError):
        return error.status_code in {408, 429, 500, 502, 503, 504}
    return isinstance(error, httpx.TransportError)


def asked_wait(error: BaseException) -> float | None:
    """Sarvam can say how long to wait, in the Retry-After header."""
    if not isinstance(error, ApiError):
        return None
    headers = {name.lower(): value for name, value in (error.headers or {}).items()}
    seconds = headers.get("retry-after", "")
    return float(seconds) if seconds.isdecimal() else None


def to_our_error(error: ApiError | httpx.TransportError) -> AppError:
    status = error.status_code if isinstance(error, ApiError) else None
    # Nothing is wrong with the recording, so it waits. But someone has to repair the key or pay
    # first, so an early try is useless. The monitor tells us at once.
    if status in {401, 403}:
        return TemporaryProviderError("stt_auth", retry_after=3600)
    if status == 402:
        return TemporaryProviderError("stt_no_credits", retry_after=3600)
    if status is not None and 400 <= status < 500 and not is_temporary(error):
        return PermanentProviderError("stt_bad_audio")
    return TemporaryProviderError("stt_unavailable", asked_wait(error))


class SarvamSpeechToText:
    provider = "sarvam"
    model = "saaras:v4"

    def __init__(self, client: AsyncSarvamAI, pace: Pace | None = None) -> None:
        self._client = client
        self._pace = pace or NoPace()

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

    @quick_retry(is_temporary, asked_wait)
    async def _transcribe_part(self, part: Path, keyterms: list[str]) -> Transcript:
        sound = await asyncio.to_thread(part.read_bytes)
        await self._pace.wait_turn()
        response = await self._client.speech_to_text.transcribe(
            file=(part.name, sound, "audio/wav"),
            model=self.model,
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
