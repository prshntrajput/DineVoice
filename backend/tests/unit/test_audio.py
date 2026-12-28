"""These tests use the real FFmpeg."""

import wave
from pathlib import Path

import pytest

from app.core.errors import BadAudio
from app.modules.transcription import audio
from tests.sounds import make_clip

# ---------- plan_cuts: only numbers, no audio ----------


def test_short_audio_is_not_cut() -> None:
    assert audio.plan_cuts(28.0, [(10.0, 11.0)], max_part=28.0) == []


def test_cuts_in_the_middle_of_the_last_silence_before_the_limit() -> None:
    silences = [(9.0, 11.0), (19.0, 21.0), (29.0, 31.0)]

    assert audio.plan_cuts(40.0, silences, max_part=28.0) == [20.0]


def test_cuts_at_the_limit_when_nobody_stops_speaking() -> None:
    assert audio.plan_cuts(60.0, [], max_part=28.0) == [28.0, 56.0]


def test_silence_right_after_a_cut_is_not_used() -> None:
    assert audio.plan_cuts(40.0, [(1.0, 2.0)], max_part=28.0) == [28.0]


@pytest.mark.parametrize("total", [28.1, 29.0, 56.05, 84.2, 100.0, 125.0])
def test_no_part_is_too_long_or_tiny(total: float) -> None:
    points = [0.0, *audio.plan_cuts(total, [], max_part=28.0), total]
    lengths = [end - start for start, end in zip(points, points[1:], strict=False)]

    assert max(lengths) <= 28.0
    assert min(lengths) >= 0.99


# ---------- real FFmpeg ----------


@pytest.mark.parametrize("name", ["chrome.webm", "iphone.mp4", "phone.m4a", "whatsapp.ogg"])
def test_every_format_becomes_16khz_mono(tmp_path: Path, name: str) -> None:
    codec = "aac" if name.endswith(("mp4", "m4a")) else "libopus"
    clip = make_clip(tmp_path / name, "1", 3, "-ac", "2", "-c:a", codec)

    audio.to_wav(clip, tmp_path / "out.wav", max_seconds=60)

    with wave.open(str(tmp_path / "out.wav")) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
    assert audio.duration(tmp_path / "out.wav") == pytest.approx(3, abs=0.1)


def test_converting_stops_at_the_limit(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "long.webm", "1", 20, "-c:a", "libopus")

    audio.to_wav(clip, tmp_path / "out.wav", max_seconds=5)

    assert audio.duration(tmp_path / "out.wav") == pytest.approx(5, abs=0.1)


def test_a_file_that_is_not_audio_is_refused(tmp_path: Path) -> None:
    fake = tmp_path / "virus.m4a"
    fake.write_bytes(b"MZ this is a program, not audio")

    with pytest.raises(BadAudio, match="stt_bad_audio"):
        audio.to_wav(fake, tmp_path / "out.wav", max_seconds=60)


def test_finds_silence_at_the_start_middle_and_end(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.wav", "between(t,2,5)+between(t,6,8)", 10)

    silences = audio.find_silences(clip)

    assert [(round(a), round(b)) for a, b in silences] == [(0, 2), (5, 6), (8, 10)]


def test_file_title_cannot_fake_a_silence(tmp_path: Path) -> None:
    title = "title=silence_start: 1"
    clip = make_clip(tmp_path / "evil.webm", "1", 3, "-c:a", "libopus", "-metadata", title)

    audio.to_wav(clip, tmp_path / "out.wav", max_seconds=60)

    assert audio.find_silences(tmp_path / "out.wav") == []


def test_split_keeps_all_sound(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.wav", "1", 9)

    parts = audio.split(clip, [2.0, 5.0])

    assert [round(audio.duration(part), 1) for part in parts] == [2.0, 3.0, 4.0]
