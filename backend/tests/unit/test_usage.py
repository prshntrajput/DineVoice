import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.modules.usage.meter import UsageFile, UsageList, UsageMeter
from app.modules.usage.prices import RUPEES_PER_DOLLAR, find_price

pytestmark = pytest.mark.anyio


def test_text_model_is_paid_by_tokens() -> None:
    rupees = find_price("gemini-3.5-flash-lite").rupees(1_000_000, 1_000_000, 0)

    assert rupees == (Decimal("0.30") + Decimal("2.50")) * RUPEES_PER_DOLLAR


def test_speech_model_is_paid_by_time() -> None:
    assert find_price("saaras:v4").rupees(0, 0, audio_seconds=30) == Decimal("0.245")


def test_the_default_model_has_a_price() -> None:
    find_price(get_settings().llm_model)


async def test_unknown_model_fails_before_the_call() -> None:
    called = False

    with pytest.raises(ValueError, match="No price for the model 'new-model'"):
        async with UsageMeter(UsageList()).measure("extraction", "x", "new-model"):
            called = True

    assert not called


async def test_failed_call_is_saved_too() -> None:
    usage = UsageList()

    with pytest.raises(RuntimeError):
        async with UsageMeter(usage).measure("extraction", "gemini", "gemini-3.5-flash-lite"):
            raise RuntimeError

    assert [call.ok for call in usage.calls] == [False]


async def test_file_gets_one_line_for_each_call(tmp_path: Path) -> None:
    file = tmp_path / "usage.jsonl"
    meter = UsageMeter(UsageFile(file))

    for _ in range(2):
        async with meter.measure("transcription", "sarvam", "saaras:v4") as call:
            call.audio_seconds = 60

    lines = [json.loads(line) for line in file.read_text().splitlines()]
    assert [(line["step"], line["cost_inr"], line["ok"]) for line in lines] == [
        ("transcription", "0.49", True)
    ] * 2
