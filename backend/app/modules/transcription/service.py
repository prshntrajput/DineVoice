"""One recording goes in, one text comes out."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.errors import BadAudio
from app.modules.transcription import audio
from app.modules.usage.meter import UsageMeter
from app.providers.interfaces import SpeechToText, Transcript

EXTRA_SECONDS = 5  # slow browsers stop a little late
MIN_SOUND_SECONDS = 1.0

# FFmpeg uses a lot of CPU. Two threads mean: never more than two at the same time.
FFMPEG_THREADS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ffmpeg")


@dataclass(frozen=True)
class PreparedAudio:
    seconds: float
    parts: list[Path]


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: Transcript
    audio_seconds: float
    part_count: int


class TranscriptionService:
    def __init__(
        self,
        stt: SpeechToText,
        max_recording_seconds: float,
        max_part_seconds: float,
        usage: UsageMeter,
    ) -> None:
        self._stt = stt
        self._usage = usage
        self._max_seconds = max_recording_seconds + EXTRA_SECONDS
        self._max_part = max_part_seconds

    async def transcribe(self, recording: Path, keyterms: list[str]) -> TranscriptionResult:
        # "with" deletes the folder at the end, also when something fails.
        with TemporaryDirectory(prefix="dinevoice-") as folder:
            # FFmpeg blocks, so it runs in a thread and other jobs can go on.
            prepared = await asyncio.get_running_loop().run_in_executor(
                FFMPEG_THREADS, self._prepare, recording, Path(folder)
            )
            async with self._usage.measure(
                "transcription", self._stt.provider, self._stt.model
            ) as call:
                transcript = await self._stt.transcribe(prepared.parts, keyterms)
                call.audio_seconds = prepared.seconds
        if not transcript.text:
            raise BadAudio("no_speech")
        return TranscriptionResult(transcript, prepared.seconds, len(prepared.parts))

    def _prepare(self, recording: Path, folder: Path) -> PreparedAudio:
        """Everything that is free. Bad recordings stop here, before we pay Sarvam."""
        wav = folder / "full.wav"
        # One second more than allowed, so we can still see that a recording is too long.
        audio.to_wav(recording, wav, max_seconds=self._max_seconds + 1)

        seconds = audio.duration(wav)
        if seconds > self._max_seconds:
            raise BadAudio("audio_too_long")

        silences = audio.find_silences(wav)
        if seconds - sum(end - start for start, end in silences) < MIN_SOUND_SECONDS:
            raise BadAudio("no_speech")

        cuts = audio.plan_cuts(seconds, silences, self._max_part)
        return PreparedAudio(seconds, audio.split(wav, cuts))
