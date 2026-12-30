"""The real Sarvam package talks to a fake server here. No internet, no cost."""

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from sarvamai import AsyncSarvamAI

from app.core.errors import AppError, PermanentProviderError, TemporaryProviderError
from app.providers.sarvam_stt import SarvamSpeechToText

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("waits")]

Answer = httpx.Response | Exception


def good(text: str, language: str | None = "hi-IN") -> httpx.Response:
    return httpx.Response(200, json={"transcript": text, "language_code": language})


def bad(status: int, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": "no"}}, headers=headers)


class FakeServer:
    def __init__(self, *answers: Answer) -> None:
        self.answers = list(answers)
        self.bodies: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(request.read().decode())
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_stt(server: Callable[[httpx.Request], httpx.Response]) -> SarvamSpeechToText:
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    return SarvamSpeechToText(AsyncSarvamAI(api_subscription_key="test", httpx_client=http))


@pytest.fixture
def parts(tmp_path: Path) -> list[Path]:
    files = [tmp_path / f"part{number}.wav" for number in range(3)]
    for file in files:
        file.write_bytes(file.name.encode())
    return files


async def test_joins_parts_in_order(parts: list[Path]) -> None:
    server = FakeServer(good(" Coffee "), good("ठंडी थी"), good("but service good", "en-IN"))

    transcript = await make_stt(server).transcribe(parts, [])

    assert transcript.text == "Coffee ठंडी थी but service good"
    assert transcript.language_code == "hi-IN"
    assert [f"part{i}.wav" in body for i, body in enumerate(server.bodies)] == [True] * 3


async def test_sends_our_settings_and_menu_words(parts: list[Path]) -> None:
    server = FakeServer(good("ok"))

    await make_stt(server).transcribe(parts[:1], ["paneer tikka"])

    for expected in ("saaras:v4", "codemix", "unknown", '["paneer tikka"]'):
        assert expected in server.bodies[0]


async def test_quiet_first_part_does_not_decide_the_language(parts: list[Path]) -> None:
    server = FakeServer(good("", None), good("खाना अच्छा था", "hi-IN"))

    transcript = await make_stt(server).transcribe(parts[:2], [])

    assert (transcript.text, transcript.language_code) == ("खाना अच्छा था", "hi-IN")


async def test_no_words_at_all_gives_empty_text(parts: list[Path]) -> None:
    transcript = await make_stt(FakeServer(good(""), good(" "))).transcribe(parts[:2], [])

    assert transcript.text == ""


async def test_429_two_times_then_good(parts: list[Path], waits: list[float]) -> None:
    server = FakeServer(bad(429), bad(429), good("ok"))

    transcript = await make_stt(server).transcribe(parts[:1], [])

    assert transcript.text == "ok"
    assert len(server.bodies) == 3
    assert len(waits) == 2


async def test_waits_as_long_as_sarvam_asks(parts: list[Path], waits: list[float]) -> None:
    server = FakeServer(bad(429, {"Retry-After": "7"}), bad(429, {"Retry-After": "60"}), good("ok"))

    await make_stt(server).transcribe(parts[:1], [])

    assert waits == [7, 60]


async def test_a_long_wait_is_for_later_and_not_for_a_quick_retry(
    parts: list[Path], waits: list[float]
) -> None:
    server = FakeServer(bad(429, {"Retry-After": "61"}), good("ok"))

    with pytest.raises(TemporaryProviderError) as caught:
        await make_stt(server).transcribe(parts[:1], [])

    assert (len(server.bodies), waits) == (1, [])
    assert caught.value.retry_after == 61


@pytest.mark.parametrize(
    ("answer", "error_class", "code", "calls"),
    [
        (bad(503), TemporaryProviderError, "stt_unavailable", 3),
        (bad(429), TemporaryProviderError, "stt_unavailable", 3),
        (httpx.ReadTimeout("slow"), TemporaryProviderError, "stt_unavailable", 3),
        (httpx.ConnectError("no network"), TemporaryProviderError, "stt_unavailable", 3),
        (bad(402), TemporaryProviderError, "stt_no_credits", 1),
        (bad(401), TemporaryProviderError, "stt_auth", 1),
        (bad(403), TemporaryProviderError, "stt_auth", 1),
        (bad(400), PermanentProviderError, "stt_bad_audio", 1),
        (bad(422), PermanentProviderError, "stt_bad_audio", 1),
    ],
)
async def test_errors_become_our_errors(
    parts: list[Path], answer: Answer, error_class: type[AppError], code: str, calls: int
) -> None:
    server = FakeServer(*[answer] * 5)

    with pytest.raises(error_class, match=code):
        await make_stt(server).transcribe(parts[:1], [])

    assert len(server.bodies) == calls
