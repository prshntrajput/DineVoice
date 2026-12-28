"""Sends each LLM call to Langfuse, so we can see what the model read and what it wrote.

Without Langfuse keys tracing is off, and everything else works the same.
"""

from contextlib import AbstractContextManager
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler
from opentelemetry.sdk.trace.export import SpanExporter

from app.core.config import Settings


def hide_text(*, data: Any, **_: Any) -> str:
    """In production Langfuse gets tokens, time and model, but never the customer's words."""
    return "[hidden]"


def create_tracer(
    settings: Settings, span_exporter: SpanExporter | None = None
) -> BaseCallbackHandler | None:
    """Tests use `span_exporter` to catch the traces in memory.

    Give the tracer to the chat model itself, not to a whole LangChain chain. A chain also sends
    its error texts, and those can hold the customer's words even when the text is hidden.
    """
    public_key = settings.langfuse_public_key
    secret_key = settings.langfuse_secret_key
    if not public_key or not secret_key:
        return None

    Langfuse(
        public_key=public_key.get_secret_value(),
        secret_key=secret_key.get_secret_value(),
        base_url=settings.langfuse_url,
        environment=settings.app_env,
        mask=hide_text if settings.app_env == "production" else None,
        span_exporter=span_exporter,
    )
    return CallbackHandler(public_key=public_key.get_secret_value())


def trace_labels(prompt_version: str) -> AbstractContextManager[Any]:
    """Every trace inside this `with` block can be found by its prompt version."""
    return propagate_attributes(tags=[prompt_version])
