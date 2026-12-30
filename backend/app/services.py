"""Connects our services with the real Sarvam, the real LLM and the real storage."""

from sarvamai import AsyncSarvamAI

from app.core.config import Settings
from app.core.db import Database
from app.core.pace import NoPace, Pace, SharedPace
from app.core.rate_limit import RateLimiter
from app.core.tracing import create_tracer
from app.modules.assistant.nodes import AssistantNodes
from app.modules.assistant.planner import Planner
from app.modules.assistant.service import Assistant
from app.modules.assistant.writer import AnswerWriter
from app.modules.extraction.service import ExtractionService
from app.modules.pipeline.service import FeedbackPipeline
from app.modules.reports.service import ReportMaker
from app.modules.reports.writer import ReportWriter
from app.modules.search.index import SearchIndex
from app.modules.search.service import SearchService
from app.modules.transcription.service import TranscriptionService
from app.modules.usage.budget import DailyBudget
from app.modules.usage.meter import UsageLog, UsageMeter
from app.providers.gemini_embedder import GeminiEmbedder, create_embedder
from app.providers.llm import LangChainLlm, create_llm
from app.providers.s3_storage import S3Storage, create_s3_client
from app.providers.sarvam_stt import SarvamSpeechToText


class Ai:
    """The real AI services. With a limiter, all processes together keep to one speed."""

    def __init__(self, settings: Settings, limiter: RateLimiter | None = None) -> None:
        self._settings = settings
        self._limiter = limiter

    def speech_to_text(self) -> SarvamSpeechToText:
        key = self._settings.sarvam_api_key.get_secret_value()
        pace = self._pace("sarvam", self._settings.sarvam_calls_per_minute)
        return SarvamSpeechToText(AsyncSarvamAI(api_subscription_key=key), pace)

    def llm(self) -> LangChainLlm:
        tracer = create_tracer(self._settings)
        pace = self._pace("llm", self._settings.llm_calls_per_minute)
        return create_llm(self._settings, tracer, pace=pace)

    def embedder(self) -> GeminiEmbedder:
        pace = self._pace("embedder", self._settings.embedding_texts_per_minute)
        return create_embedder(self._settings, pace=pace)

    def _pace(self, service: str, per_minute: int) -> Pace:
        return SharedPace(self._limiter, service, per_minute) if self._limiter else NoPace()


# The next two are for our small commands and the evals, without a database.


def create_transcription_service(settings: Settings, usage: UsageLog) -> TranscriptionService:
    return TranscriptionService(
        Ai(settings).speech_to_text(),
        max_recording_seconds=settings.max_recording_seconds,
        max_part_seconds=settings.max_audio_part_seconds,
        usage=UsageMeter(usage),
    )


def create_extraction_service(settings: Settings, usage: UsageLog) -> ExtractionService:
    return ExtractionService(Ai(settings).llm(), settings.extraction_prompt, UsageMeter(usage))


def create_pipeline(
    settings: Settings, database: Database, limiter: RateLimiter
) -> FeedbackPipeline:
    ai = Ai(settings, limiter)
    return FeedbackPipeline(
        database,
        storage=S3Storage(create_s3_client(settings), settings.s3_bucket),
        stt=ai.speech_to_text(),
        llm=ai.llm(),
        search_index=SearchIndex(database, ai.embedder()),
        budget=DailyBudget(database, settings.max_rupees_per_day),
        settings=settings,
    )


def create_report_maker(
    settings: Settings, database: Database, limiter: RateLimiter
) -> ReportMaker:
    writer = ReportWriter(Ai(settings, limiter).llm(), settings.report_prompt)
    return ReportMaker(database, writer, DailyBudget(database, settings.max_rupees_per_day))


def create_assistant(settings: Settings, database: Database, limiter: RateLimiter) -> Assistant:
    ai = Ai(settings, limiter)
    llm = ai.llm()
    nodes = AssistantNodes(
        database,
        Planner(llm, settings.plan_prompt),
        SearchService(database, ai.embedder()),
        AnswerWriter(llm, settings.answer_prompt),
    )
    budget = DailyBudget(database, settings.max_rupees_per_day)
    return Assistant(database, limiter, nodes, budget)


def create_search_index(
    settings: Settings, database: Database, limiter: RateLimiter
) -> SearchIndex:
    return SearchIndex(database, Ai(settings, limiter).embedder())
