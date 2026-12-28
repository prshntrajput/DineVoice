from pathlib import Path

import pytest

from app.modules.feedback.file_type import audio_type
from tests.sounds import make_clip


@pytest.mark.parametrize("name", ["a.webm", "a.ogg", "a.wav", "a.mp4", "a.m4a"])
def test_real_recordings_are_accepted(tmp_path: Path, name: str) -> None:
    codec = ["-c:a", "libopus"] if name.endswith(("webm", "ogg")) else []
    clip = make_clip(tmp_path / name, "1", 0.2, *codec)

    assert audio_type(clip.read_bytes())


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"MZ\x90\x00 a Windows program",
        b"\x7fELF a Linux program",
        b"%PDF-1.7",
        b"\x89PNG\r\n\x1a\n",
        b"RIFF\x00\x00\x00\x00AVI a video",
        b"<html>ftyp</html>",
        b"#EXTM3U a playlist that could make FFmpeg open other files",
    ],
)
def test_other_files_are_refused(content: bytes) -> None:
    assert audio_type(content) is None
