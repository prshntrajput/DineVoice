"""The real Google package talks to a fake Google here. No internet, no cost."""

import json
from typing import Any

import httpx2
import pytest

from app.core.config import get_settings
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.providers.gemini_embedder import create_embedder
from app.providers.interfaces import VECTOR_SIZE
from tests.unit.test_llm import Answer, FakeGoogle, fails

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("waits")]

KEY_PROBLEM = {"reason": "API_KEY_INVALID"}


def vectors(*first_numbers: float, size: int = VECTOR_SIZE) -> httpx2.Response:
    found = [{"values": [number] + [0.0] * (size - 1)} for number in first_numbers]
    answer = {"embeddings": found, "usageMetadata": {"promptTokenCount": 12}}
    return httpx2.Response(200, json=answer)


def embedder(*answers: Answer) -> tuple[Any, FakeGoogle]:
    google = FakeGoogle(*answers)
    return create_embedder(get_settings(), httpx2.MockTransport(google)), google


async def test_each_text_gets_its_own_vector() -> None:
    maker, google = embedder(vectors(1, 2))

    made = await maker.embed_texts(["coffee: It was cold.", "bill: It was late."])

    assert [vector[0] for vector in made.values] == [1, 2]
    assert made.input_tokens == 12
    asked = google.requests[0]["requests"]
    texts = [one["content"]["parts"][0]["text"] for one in asked]
    assert texts == [
        "title: none | text: coffee: It was cold.",
        "title: none | text: bill: It was late.",
    ]
    assert "gemini-embedding-2" in google.urls[0]
    assert "768" in json.dumps(asked[0])


async def test_a_question_is_marked_as_a_question() -> None:
    maker, google = embedder(vectors(1))
    await maker.embed_question("why is the coffee bad")
    assert "task: search result | query: why is the coffee bad" in json.dumps(google.requests[0])


@pytest.mark.parametrize(
    "answer", [vectors(1), vectors(1, 2, 3), vectors(), vectors(1, 2, size=3072)]
)
async def test_one_mixed_vector_for_two_texts_is_not_a_success(answer: httpx2.Response) -> None:
    maker, _ = embedder(answer)
    with pytest.raises(PermanentProviderError, match="bad_vectors"):
        await maker.embed_texts(["a", "b"])


@pytest.mark.parametrize("problem", [fails(503), fails(429), httpx2.ConnectTimeout("slow")])
async def test_a_short_problem_is_tried_again(problem: Answer) -> None:
    maker, google = embedder(problem, vectors(1))
    assert len((await maker.embed_texts(["a"])).values) == 1
    assert len(google.requests) == 2


async def test_after_three_tries_it_has_to_wait() -> None:
    maker, google = embedder(*[fails(503)] * 10)
    with pytest.raises(TemporaryProviderError, match="embedder_unavailable"):
        await maker.embed_texts(["a"])
    assert len(google.requests) == 3  # also no hidden tries inside the package


async def test_a_long_wait_is_not_done_here() -> None:
    maker, google = embedder(fails(429, retryDelay="3600s"))
    with pytest.raises(TemporaryProviderError) as caught:
        await maker.embed_texts(["a"])
    assert (caught.value.retry_after, len(google.requests)) == (3600, 1)


@pytest.mark.parametrize("answer", [fails(400, "INVALID_ARGUMENT", **KEY_PROBLEM), fails(404)])
async def test_a_refusal_is_not_tried_again(answer: httpx2.Response) -> None:
    maker, google = embedder(answer)
    with pytest.raises(PermanentProviderError, match="embedder_refused"):
        await maker.embed_texts(["a"])
    assert len(google.requests) == 1
