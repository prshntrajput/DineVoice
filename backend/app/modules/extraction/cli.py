"""Turn one recording, or one typed sentence, into observations.

This calls the real Sarvam and the real LLM. Use only your own test recordings.

uv run python -m app.modules.extraction.cli clip.m4a
uv run python -m app.modules.extraction.cli --text "Dal अच्छी थी but service slow थी"
"""

import argparse
import asyncio
import sys
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.modules.extraction.service import ExtractionResult
from app.modules.usage.meter import UsageFile, UsageLog
from app.services import create_extraction_service, create_transcription_service


async def read_feedback(
    settings: Settings, usage: UsageLog, clip: Path | None, text: str
) -> tuple[str, ExtractionResult]:
    if clip:
        heard = await create_transcription_service(settings, usage).transcribe(clip, keyterms=[])
        text = heard.transcript.text
    return text, await create_extraction_service(settings, usage).extract(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Turn feedback into observations.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("clip", type=Path, nargs="?")
    source.add_argument("--text", default="")
    args = parser.parse_args()
    if args.clip and not args.clip.is_file():
        parser.error(f"file not found: {args.clip}")

    clip = args.clip.resolve() if args.clip else None
    settings = get_settings()
    usage = UsageFile(settings.usage_file)
    try:
        text, result = asyncio.run(read_feedback(settings, usage, clip, args.text))
    except AppError as error:
        print(f"failed: {error.code}", file=sys.stderr)
        return 1

    print(f"transcript: {text}", file=sys.stderr)
    print(
        f"[{result.tries} try/tries, {result.input_tokens} tokens in, "
        f"{result.output_tokens} tokens out, ₹{usage.total_rupees():.2f} for everything]",
        file=sys.stderr,
    )
    if result.analysis is None:
        print("needs_review:", *result.problems, sep="\n- ", file=sys.stderr)
        return 1
    print(result.analysis.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
