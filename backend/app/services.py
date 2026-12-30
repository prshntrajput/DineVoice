"""Connects our services with the real Sarvam, the real LLM and the real storage."""

from sarvamai import AsyncSarvamAI

from app.core.config import Settings
from app.core.db import Database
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
from app.modules.usage.meter import UsageLog, UsageMeter
from app.providers.gemini_embedder import create_embedder
from app.providers.llm import create_llm
from app.providers.s3_storage import S3Storage, create_s3_client
from app.providers.sarvam_stt import SarvamSpeechToText


def create_speech_to_text(settings: Settings) -> SarvamSpeechToText:
    client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key.get_secret_value())
    return SarvamSpeechToText(client)


def create_transcription_service(settings: Settings, usage: UsageLog) -> TranscriptionService:
    return TranscriptionService(
        create_speech_to_text(settings),
        max_recording_seconds=settings.max_recording_seconds,
        max_part_seconds=settings.max_audio_part_seconds,
        usage=UsageMeter(usage),
    )


def create_extraction_service(settings: Settings, usage: UsageLog) -> ExtractionService:
    llm = create_llm(settings, create_tracer(settings))
    return ExtractionService(llm, settings.extraction_prompt, UsageMeter(usage))


def create_pipeline(settings: Settings, database: Database) -> FeedbackPipeline:
    return FeedbackPipeline(
        database,
        storage=S3Storage(create_s3_client(settings), settings.s3_bucket),
        stt=create_speech_to_text(settings),
        llm=create_llm(settings, create_tracer(settings)),
        search_index=create_search_index(settings, database),
        settings=settings,
    )


def create_report_maker(settings: Settings, database: Database) -> ReportMaker:
    llm = create_llm(settings, create_tracer(settings))
    return ReportMaker(database, ReportWriter(llm, settings.report_prompt))


def create_assistant(settings: Settings, database: Database, limiter: RateLimiter) -> Assistant:
    llm = create_llm(settings, create_tracer(settings))
    nodes = AssistantNodes(
        database,
        Planner(llm, settings.plan_prompt),
        SearchService(database, create_embedder(settings)),
        AnswerWriter(llm, settings.answer_prompt),
    )
    return Assistant(database, limiter, nodes)


def create_search_index(settings: Settings, database: Database) -> SearchIndex:
    return SearchIndex(database, create_embedder(settings))
