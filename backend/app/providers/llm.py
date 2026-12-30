"""The only file that knows which AI company answers our questions.

To use another company, build its LangChain model in create_llm. LangChain gives all
companies the same error classes, so the rest of this file stays almost the same.
"""

import re
from typing import Any, cast

import httpx2
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import (
    ModelAuthenticationError,
    ModelError,
    ModelPermissionDeniedError,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import AppError, PermanentProviderError, TemporaryProviderError
from app.core.pace import NoPace, Pace
from app.providers.interfaces import LlmAnswer
from app.providers.retries import quick_retry


def create_llm(
    settings: Settings,
    tracer: BaseCallbackHandler | None = None,
    client_args: dict[str, Any] | None = None,
    pace: Pace | None = None,
) -> "LangChainLlm":
    """Tests use `client_args` to put a fake server in place of Google."""
    # No temperature here: Gemini 3.5 ignores it.
    chat_model = ChatGoogleGenerativeAI(
        model=settings.llm_model,
        api_key=settings.gemini_api_key,
        timeout=30,
        max_output_tokens=4096,
        max_retries=1,  # 1 means "no hidden retries". 0 would mean "Google's default", which is 5.
        callbacks=[tracer] if tracer else None,
        client_args=client_args,
    )
    return LangChainLlm(chat_model, provider="gemini", model=settings.llm_model, pace=pace)


def is_temporary(error: BaseException) -> bool:
    if isinstance(error, ModelError):
        return error.is_retryable
    return isinstance(error, httpx2.TransportError)  # timeout or no network


def asked_wait(error: BaseException) -> float | None:
    """Google writes the waiting time into the error text, like 'retryDelay': '34s'."""
    found = re.search(r"'retryDelay': '(\d+)", str(error))
    return float(found.group(1)) if found else None


def to_our_error(error: ModelError | httpx2.TransportError) -> AppError:
    if is_temporary(error):
        return TemporaryProviderError("llm_unavailable", asked_wait(error))
    # For a wrong key, Google answers "400 bad request" and not "401 wrong key".
    wrong_key = isinstance(error, ModelAuthenticationError | ModelPermissionDeniedError)
    if wrong_key or "API_KEY_INVALID" in str(error):
        # The feedback is fine, so it waits until someone has repaired the key.
        return TemporaryProviderError("llm_auth", retry_after=3600)
    return PermanentProviderError("llm_bad_request")


def explain(error: BaseException | None) -> str:
    """Say in plain words why the answer did not fit the shape, so the LLM can fix it."""
    cause = error.__cause__ if error else None
    if isinstance(cause, ValidationError):
        details = cause.errors(include_url=False, include_input=False)
        return "; ".join(
            f"{'.'.join(str(step) for step in detail['loc'])}: {detail['msg']}"
            for detail in details
        )
    return "The answer was empty or not valid JSON."


class LangChainLlm:
    def __init__(
        self, chat_model: BaseChatModel, provider: str, model: str, pace: Pace | None = None
    ) -> None:
        self._chat_model = chat_model
        self._pace = pace or NoPace()
        self.provider = provider
        self.model = model

    async def ask[Shape: BaseModel](
        self, rules: str, data: str, shape: type[Shape]
    ) -> LlmAnswer[Shape]:
        try:
            result = await self._call(rules, data, shape)
        except (ModelError, httpx2.TransportError) as error:
            raise to_our_error(error) from error

        value = cast(Shape | None, result["parsed"])
        usage = result["raw"].usage_metadata or {}
        return LlmAnswer(
            value=value,
            problem=explain(result["parsing_error"]) if value is None else None,
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
        )

    @quick_retry(is_temporary, asked_wait)
    async def _call(self, rules: str, data: str, shape: type[BaseModel]) -> dict[str, Any]:
        # include_raw gives us the token count, and an error text instead of an exception.
        chat_model = self._chat_model.with_structured_output(
            shape, include_raw=True, method="json_schema"
        )
        await self._pace.wait_turn()
        answer = await chat_model.ainvoke([SystemMessage(rules), HumanMessage(data)])
        return cast(dict[str, Any], answer)
