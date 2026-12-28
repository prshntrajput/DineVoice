"""Connects our services with the real Sarvam and the real LLM."""

from sarvamai import AsyncSarvamAI

from app.core.config import Settings
from app.modules.extraction.service import ExtractionService
from app.modules.transcription.service import TranscriptionService
from app.providers.llm import LangChainLlm, create_chat_model
from app.providers.sarvam_stt import SarvamSpeechToText


def create_transcription_service(settings: Settings) -> TranscriptionService:
    client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key.get_secret_value())
    return TranscriptionService(
        SarvamSpeechToText(client),
        max_recording_seconds=settings.max_recording_seconds,
        max_part_seconds=settings.max_audio_part_seconds,
    )


def create_extraction_service(settings: Settings) -> ExtractionService:
    llm = LangChainLlm(create_chat_model(settings))
    return ExtractionService(llm, prompt_version=settings.extraction_prompt)
