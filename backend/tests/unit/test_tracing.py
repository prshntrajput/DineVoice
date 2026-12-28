"""The traces stay in memory here. Nothing is sent to Langfuse."""

import uuid
from collections.abc import Sequence

import httpx2
import pytest
from langfuse import get_client
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core.config import get_settings
from app.core.tracing import create_tracer
from app.modules.extraction.service import ExtractionService
from app.modules.usage.meter import UsageList, UsageMeter
from app.providers.llm import create_llm
from tests.unit.test_llm import FakeGoogle, says

pytestmark = pytest.mark.anyio

TRANSCRIPT = "secretword अच्छा था"
GOOD = '{"summary": "secretword", "observations": []}'
WRONG_SHAPE = '{"summary": "secretword"}'


@pytest.fixture
def public_key(monkeypatch: pytest.MonkeyPatch) -> str:
    """Langfuse keeps one client for each key, so each test gets its own key."""
    key = f"pk-{uuid.uuid4()}"
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", key)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    return key


async def trace_one_feedback(
    public_key: str, exporter: SpanExporter, *answers: httpx2.Response
) -> None:
    settings = get_settings()
    client_args = {"transport": httpx2.MockTransport(FakeGoogle(*answers))}
    llm = create_llm(settings, create_tracer(settings, exporter), client_args)
    await ExtractionService(llm, "extract_v1", UsageMeter(UsageList())).extract(TRANSCRIPT)
    get_client(public_key=public_key).flush()


def everything_in(spans: Sequence[ReadableSpan]) -> str:
    return "".join(span.to_json() for span in spans)


async def test_on_our_computer_we_see_the_full_text(public_key: str) -> None:
    exporter = InMemorySpanExporter()

    await trace_one_feedback(public_key, exporter, says(GOOD))

    spans = exporter.get_finished_spans()
    assert len(spans) == 1  # one LLM call = one trace, without LangChain's inner steps
    assert "secretword" in everything_in(spans)
    assert "extract_v1" in everything_in(spans)


async def test_in_production_the_customers_words_are_never_sent(
    public_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    exporter = InMemorySpanExporter()

    # A wrong shape is the dangerous case: the error text repeats the full answer.
    await trace_one_feedback(public_key, exporter, says(WRONG_SHAPE), says(GOOD))

    spans = exporter.get_finished_spans()
    assert len(spans) == 2
    assert "secretword" not in everything_in(spans)
    assert "extract_v1" in everything_in(spans)
    assert "gemini-3.5-flash-lite" in everything_in(spans)


async def test_feedback_still_works_when_langfuse_is_down(public_key: str) -> None:
    class BrokenExporter(SpanExporter):
        def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
            raise ConnectionError("Langfuse is down")

    await trace_one_feedback(public_key, BrokenExporter(), says(GOOD))


async def test_no_keys_means_no_tracing() -> None:
    assert create_tracer(get_settings()) is None
