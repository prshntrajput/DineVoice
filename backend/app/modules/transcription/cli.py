"""Try speech to text on one recording. This calls the real Sarvam and costs a little money.

uv run python -m app.modules.transcription.cli clip.m4a
uv run python -m app.modules.transcription.cli clip.m4a --menu "paneer tikka, cold coffee"
"""

import argparse
import asyncio
import sys
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.usage.meter import UsageFile
from app.services import create_transcription_service


def main() -> int:
    parser = argparse.ArgumentParser(description="Turn one recording into text.")
    parser.add_argument("clip", type=Path)
    parser.add_argument("--menu", default="", help="dish names, with commas between them")
    args = parser.parse_args()
    if not args.clip.is_file():
        parser.error(f"file not found: {args.clip}")

    settings = get_settings()
    usage = UsageFile(settings.usage_file)
    service = create_transcription_service(settings, usage)
    menu = [word.strip() for word in args.menu.split(",") if word.strip()]

    try:
        result = asyncio.run(service.transcribe(args.clip.resolve(), menu))
    except AppError as error:
        print(f"failed: {error.code}", file=sys.stderr)
        return 1

    print(result.transcript.text)
    print(
        f"[{result.audio_seconds:.1f} s, {result.part_count} part(s), "
        f"language {result.transcript.language_code}, ₹{usage.total_rupees():.2f}]",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
