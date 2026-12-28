"""Connects our services with the real Sarvam and the real LLM."""

from sarvamai import AsyncSarvamAI

from app.core.config import Settings
from app.core.tracing import create_tracer
from app.modules.extraction.service import ExtractionService
from app.modules.transcription.service import TranscriptionService
from app.modules.usage.meter import UsageLog, UsageMeter
from app.providers.llm import create_llm
from app.providers.sarvam_stt import SarvamSpeechToText


def create_transcription_service(settings: Settings, usage: UsageLog) -> TranscriptionService:
    client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key.get_secret_value())
    return TranscriptionService(
        SarvamSpeechToText(client),
        max_recording_seconds=settings.max_recording_seconds,
        max_part_seconds=settings.max_audio_part_seconds,
        usage=UsageMeter(usage),
    )


def create_extraction_service(settings: Settings, usage: UsageLog) -> ExtractionService:
    llm = create_llm(settings, create_tracer(settings))
    return ExtractionService(llm, settings.extraction_prompt, UsageMeter(usage))
