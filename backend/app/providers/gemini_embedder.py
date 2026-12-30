"""The only file that knows which AI company makes our vectors.

A vector is a list of numbers that holds the meaning of a text. Texts with a similar meaning get
similar numbers, even if they share no word.
"""

import httpx2
from google import genai
from google.genai import errors, types

from app.core.config import Settings
from app.core.errors import AppError, PermanentProviderError, TemporaryProviderError
from app.core.pace import NoPace, Pace
from app.providers.interfaces import VECTOR_SIZE, Vectors
from app.providers.llm import asked_wait
from app.providers.retries import quick_retry

TIMEOUT_SECONDS = 30
TOO_MANY_REQUESTS = 429


def create_embedder(
    settings: Settings,
    transport: httpx2.AsyncBaseTransport | None = None,
    pace: Pace | None = None,
) -> "GeminiEmbedder":
    """Tests use `transport` to put a fake server in place of Google."""
    http = httpx2.AsyncClient(transport=transport, timeout=TIMEOUT_SECONDS)
    client = genai.Client(
        api_key=settings.gemini_api_key.get_secret_value(),
        http_options=types.HttpOptions(httpx_async_client=http),
    )
    return GeminiEmbedder(client, settings.embedding_model, pace)


def is_temporary(error: BaseException) -> bool:
    if isinstance(error, errors.APIError):
        return error.code == TOO_MANY_REQUESTS or error.code >= 500
    return isinstance(error, httpx2.TransportError)  # timeout or no network


def to_our_error(error: errors.APIError | httpx2.TransportError) -> AppError:
    if is_temporary(error):
        return TemporaryProviderError("embedder_unavailable", asked_wait(error))
    return PermanentProviderError("embedder_refused")


class GeminiEmbedder:
    provider = "gemini"

    def __init__(self, client: genai.Client, model: str, pace: Pace | None = None) -> None:
        self._client = client
        self._pace = pace or NoPace()
        self.model = model

    # This model has no setting for the task. It wants it written in the text, like this.

    async def embed_texts(self, texts: list[str]) -> Vectors:
        return await self._embed([f"title: none | text: {text}" for text in texts])

    async def embed_question(self, question: str) -> Vectors:
        return await self._embed([f"task: search result | query: {question}"])

    async def _embed(self, texts: list[str]) -> Vectors:
        try:
            answer = await self._call(texts)
        except (errors.APIError, httpx2.TransportError) as error:
            raise to_our_error(error) from error
        vectors = [found.values or [] for found in answer.embeddings or []]
        # Without this check, one mixed vector for all texts would look like a success.
        if [len(vector) for vector in vectors] != [VECTOR_SIZE] * len(texts):
            raise PermanentProviderError("bad_vectors")
        usage = answer.usage_metadata
        return Vectors(vectors, input_tokens=(usage.prompt_token_count or 0) if usage else 0)

    @quick_retry(is_temporary, asked_wait)
    async def _call(self, texts: list[str]) -> types.EmbedContentResponse:
        await self._pace.wait_turn(len(texts))
        # Each text needs its own Content. A simple list of texts gives one vector for all of them.
        return await self._client.aio.models.embed_content(
            model=self.model,
            contents=[types.Content(parts=[types.Part(text=text)]) for text in texts],
            config=types.EmbedContentConfig(output_dimensionality=VECTOR_SIZE),
        )
