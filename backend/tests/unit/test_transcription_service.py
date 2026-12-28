import os
import tempfile
from pathlib import Path

import pytest

from app.core.errors import BadAudio, TemporaryProviderError
from app.modules.transcription import audio
from app.modules.transcription.service import TranscriptionService
from app.modules.usage.meter import UsageList, UsageMeter
from app.providers.interfaces import Transcript
from tests.sounds import make_clip

pytestmark = pytest.mark.anyio


class FakeSpeechToText:
    """Stands in for Sarvam. Fast, free, and it remembers what it got."""

    provider = "fake"
    model = "saaras:v4"

    def __init__(self, text: str = "service अच्छी थी", error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.lengths: list[float] = []
        self.names: list[str] = []
        self.keyterms: list[str] = []

    async def transcribe(self, parts: list[Path], keyterms: list[str]) -> Transcript:
        self.names = [part.name for part in parts]
        self.lengths = [audio.duration(part) for part in parts]
        self.keyterms = keyterms
        if self.error:
            raise self.error
        return Transcript(text=self.text, language_code="hi-IN")


def make_service(stt: FakeSpeechToText, usage: UsageList | None = None) -> TranscriptionService:
    meter = UsageMeter(usage or UsageList())
    return TranscriptionService(stt, max_recording_seconds=120, max_part_seconds=28, usage=meter)


@pytest.fixture(autouse=True)
def temp_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


async def test_short_clip_is_one_part(tmp_path: Path) -> None:
    stt = FakeSpeechToText()
    usage = UsageList()
    clip = make_clip(tmp_path / "clip.webm", "1", 5, "-c:a", "libopus")

    result = await make_service(stt, usage).transcribe(clip, ["cold coffee"])

    assert result.transcript.text == "service अच्छी थी"
    assert result.audio_seconds == pytest.approx(5, abs=0.1)
    assert result.part_count == 1
    assert stt.keyterms == ["cold coffee"]
    assert usage.calls[0].audio_seconds == result.audio_seconds


async def test_long_clip_is_cut_at_silence_and_stays_in_order(tmp_path: Path) -> None:
    stt = FakeSpeechToText()
    # Speaks 9 seconds, then is quiet for 1 second, again and again.
    clip = make_clip(tmp_path / "clip.webm", "lt(mod(t,10),9)", 120, "-c:a", "libopus")

    result = await make_service(stt).transcribe(clip, [])

    assert stt.names == [f"part{i}.wav" for i in range(result.part_count)]
    assert max(stt.lengths) <= 28
    assert sum(stt.lengths) == pytest.approx(120, abs=0.2)
    assert stt.lengths[0] == pytest.approx(19.5, abs=0.1)  # the middle of a quiet second


@pytest.mark.parametrize(
    ("sound", "seconds", "code"),
    [
        ("0", 10, "no_speech"),
        ("between(t,3,3.5)", 10, "no_speech"),  # only a knock on the table
        ("1", 0.5, "no_speech"),
        ("1", 130, "audio_too_long"),
    ],
)
async def test_bad_recordings_never_reach_sarvam(
    tmp_path: Path, sound: str, seconds: float, code: str
) -> None:
    stt = FakeSpeechToText()
    usage = UsageList()
    clip = make_clip(tmp_path / "clip.wav", sound, seconds)

    with pytest.raises(BadAudio, match=code):
        await make_service(stt, usage).transcribe(clip, [])

    assert stt.names == []
    assert usage.calls == []


async def test_file_without_any_sound_data_is_no_speech(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.wav", "1", 5, "-t", "0")

    with pytest.raises(BadAudio, match="no_speech"):
        await make_service(FakeSpeechToText()).transcribe(clip, [])


async def test_noise_without_words_is_no_speech(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.wav", "1", 5)

    with pytest.raises(BadAudio, match="no_speech"):
        await make_service(FakeSpeechToText(text="")).transcribe(clip, [])


async def test_audio_is_deleted_also_after_an_error(tmp_path: Path, temp_folder: Path) -> None:
    clip = make_clip(tmp_path / "clip.wav", "1", 5)
    stt = FakeSpeechToText(error=TemporaryProviderError("stt_unavailable"))

    with pytest.raises(TemporaryProviderError):
        await make_service(stt).transcribe(clip, [])

    assert stt.names == ["full.wav"]  # the file was there while Sarvam worked
    assert os.listdir(temp_folder) == []
