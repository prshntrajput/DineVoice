"""The real Gemini package talks to a fake Google here. No internet, no cost."""

import json
from typing import Any, Literal

import httpx2
import pytest
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.errors import AppError, PermanentProviderError, TemporaryProviderError
from app.providers.llm import LangChainLlm, create_llm

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("waits")]

Answer = httpx2.Response | Exception


class Mood(BaseModel):
    mood: Literal["good", "bad"]


def says(text: str) -> httpx2.Response:
    candidate = {"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}
    usage = {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}
    return httpx2.Response(200, json={"candidates": [candidate], "usageMetadata": usage})


def fails(code: int, status: str = "ERROR", **detail: str) -> httpx2.Response:
    error = {"code": code, "message": "no", "status": status, "details": [detail]}
    return httpx2.Response(code, json={"error": error})


class FakeGoogle:
    def __init__(self, *answers: Answer) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []
        self.urls: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.read()))
        self.urls.append(str(request.url))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_llm(google: FakeGoogle) -> LangChainLlm:
    client_args = {"transport": httpx2.MockTransport(google)}
    return create_llm(get_settings(), client_args=client_args)


async def test_fills_the_shape_and_counts_tokens() -> None:
    answer = await make_llm(FakeGoogle(says('{"mood": "good"}'))).ask("rules", "data", Mood)

    assert answer.value == Mood(mood="good")
    assert answer.problem is None
    assert (answer.input_tokens, answer.output_tokens) == (10, 5)


async def test_model_name_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "gemini-other")
    google = FakeGoogle(says('{"mood": "good"}'))

    await make_llm(google).ask("rules", "data", Mood)

    assert "models/gemini-other:" in google.urls[0]


async def test_our_rules_and_customer_data_are_sent_apart() -> None:
    google = FakeGoogle(says('{"mood": "good"}'))

    await make_llm(google).ask("OUR RULES", "CUSTOMER WORDS", Mood)

    request = google.requests[0]
    assert "OUR RULES" in json.dumps(request["systemInstruction"])
    assert "CUSTOMER WORDS" not in json.dumps(request["systemInstruction"])
    assert "CUSTOMER WORDS" in json.dumps(request["contents"])


async def test_wrong_value_gives_a_clear_problem() -> None:
    answer = await make_llm(FakeGoogle(says('{"mood": "angry"}'))).ask("rules", "data", Mood)

    assert answer.value is None
    assert answer.problem == "mood: Input should be 'good' or 'bad'"
    assert answer.input_tokens == 10  # a bad answer costs money too


@pytest.mark.parametrize(
    "response",
    [
        says("Sure! Here is your answer:"),
        httpx2.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
    ],
)
async def test_text_or_a_blocked_answer_is_a_problem_and_not_a_crash(
    response: httpx2.Response,
) -> None:
    answer = await make_llm(FakeGoogle(response)).ask("rules", "data", Mood)

    assert answer.value is None
    assert answer.problem == "The answer was empty or not valid JSON."


async def test_busy_two_times_then_good(waits: list[float]) -> None:
    google = FakeGoogle(
        fails(429, "RESOURCE_EXHAUSTED", retryDelay="7s"), fails(503), says('{"mood": "bad"}')
    )

    answer = await make_llm(google).ask("rules", "data", Mood)

    assert answer.value == Mood(mood="bad")
    assert len(waits) == 2
    assert waits[0] == 7  # as long as Google asks


async def test_a_used_up_daily_limit_stops_at_once(waits: list[float]) -> None:
    google = FakeGoogle(fails(429, "RESOURCE_EXHAUSTED", retryDelay="37049s"), says("{}"))

    with pytest.raises(TemporaryProviderError, match="llm_unavailable") as caught:
        await make_llm(google).ask("rules", "data", Mood)

    assert (len(google.requests), waits) == (1, [])
    assert caught.value.retry_after == 37049


@pytest.mark.parametrize(
    ("answer", "error_class", "code", "calls"),
    [
        (fails(429), TemporaryProviderError, "llm_unavailable", 3),
        (fails(500), TemporaryProviderError, "llm_unavailable", 3),
        (httpx2.ReadTimeout("slow"), TemporaryProviderError, "llm_unavailable", 3),
        (httpx2.ConnectError("no network"), TemporaryProviderError, "llm_unavailable", 3),
        (fails(400, reason="API_KEY_INVALID"), PermanentProviderError, "llm_auth", 1),
        (fails(403), PermanentProviderError, "llm_auth", 1),
        (fails(400), PermanentProviderError, "llm_bad_request", 1),
        (fails(404), PermanentProviderError, "llm_bad_request", 1),
    ],
)
async def test_errors_become_our_errors(
    answer: Answer, error_class: type[AppError], code: str, calls: int
) -> None:
    google = FakeGoogle(*[answer] * 5)

    with pytest.raises(error_class, match=code):
        await make_llm(google).ask("rules", "data", Mood)

    assert len(google.requests) == calls
