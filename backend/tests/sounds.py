"""Makes test sounds with FFmpeg, so no recordings are in git."""

import subprocess
from pathlib import Path


def make_clip(path: Path, sound: str, seconds: float, *extra: str) -> Path:
    """Make a clip that beeps while `sound` is true (t = seconds) and is silent at other times."""
    source = f"aevalsrc='if({sound},0.3*sin(880*PI*t),0)':d={seconds}:s=48000"
    command = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source, *extra, str(path)]
    subprocess.run(command, check=True)  # noqa: S603
    return path
