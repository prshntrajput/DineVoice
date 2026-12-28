"""FFmpeg work: convert, measure, find silence, split.

These functions block. In async code call them with asyncio.to_thread.
"""

import re
import subprocess
from pathlib import Path

from app.core.errors import BadAudio

Silence = tuple[float, float]  # start and end, in seconds

FFMPEG_TIMEOUT_SECONDS = 60
# Never cut right after the last cut, and never leave a tiny piece at the end.
MIN_SECONDS_AFTER_CUT = 5.0
MIN_LAST_PART_SECONDS = 1.0


def run(*args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603 - a list of arguments, never a shell string
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",  # FFmpeg prints file titles, and those can hold broken letters
            timeout=FFMPEG_TIMEOUT_SECONDS,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise BadAudio("stt_bad_audio") from error
    return done.stdout + done.stderr


def to_wav(src: Path, dst: Path, max_seconds: float) -> None:
    """Convert any recording to 16 kHz mono WAV and stop after max_seconds.

    The stop matters: a small 5 MB file can hold hours of audio and fill our disk.
    """
    run(
        *("ffmpeg", "-y", "-protocol_whitelist", "file", "-i", str(src)),
        *("-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"),
        # Remove the title. FFmpeg prints it in the same log that find_silences reads.
        *("-map_metadata", "-1", "-t", str(max_seconds), str(dst)),
    )


def duration(path: Path) -> float:
    out = run(
        *("ffprobe", "-v", "error", "-show_entries", "format=duration"),
        *("-of", "csv=p=0", str(path)),
    )
    try:
        return float(out)
    except ValueError:  # FFmpeg says "N/A" when the file holds no sound at all
        return 0.0


def find_silences(path: Path) -> list[Silence]:
    log = run(
        *("ffmpeg", "-i", str(path)),
        *("-af", "silencedetect=noise=-35dB:d=0.4", "-f", "null", "-"),
    )
    starts = [float(x) for x in re.findall(r"silence_start: (\S+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: (\S+)", log)]
    return list(zip(starts, ends, strict=True))


def plan_cuts(total: float, silences: list[Silence], max_part: float) -> list[float]:
    """Choose where to cut, so that no part is longer than max_part."""
    middles = [(start + end) / 2 for start, end in silences]
    cuts: list[float] = []
    last = 0.0
    while total - last > max_part:
        limit = min(last + max_part, total - MIN_LAST_PART_SECONDS)
        quiet = [m for m in middles if last + MIN_SECONDS_AFTER_CUT < m <= limit]
        last = max(quiet, default=limit)
        cuts.append(last)
    return cuts


def split(path: Path, cuts: list[float]) -> list[Path]:
    """Cut the file at these seconds. The parts are saved next to it, in order."""
    if not cuts:
        return [path]
    parts: list[Path] = []
    starts = [0.0, *cuts]
    for number, start in enumerate(starts):
        part = path.with_name(f"part{number}.wav")
        end = ["-to", f"{cuts[number]:.3f}"] if number < len(cuts) else []
        run("ffmpeg", "-y", "-i", str(path), "-ss", f"{start:.3f}", *end, str(part))
        parts.append(part)
    return parts
