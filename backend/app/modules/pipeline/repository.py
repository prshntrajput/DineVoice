"""Reads what is already saved, and saves what the AI made.

Every function that saves something first checks that we still own the job.
"""

from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert as insert_or_skip
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.extraction.service import EXTRACTION_STEP
from app.modules.feedback.models import ObservationRow, TranscriptRow
from app.modules.feedback.observations import replace_observations
from app.modules.pipeline.claims import Claim, finish, update_if_mine
from app.modules.transcription.service import TranscriptionResult
from app.modules.usage.models import AiUsage


async def load_transcript(session: AsyncSession, job: Claim) -> str | None:
    return await session.scalar(
        select(TranscriptRow.text).where(
            TranscriptRow.feedback_id == job.feedback_id,
            TranscriptRow.restaurant_id == job.restaurant_id,
        )
    )


async def has_observations(session: AsyncSession, job: Claim) -> bool:
    found = await session.scalar(
        select(
            exists().where(
                ObservationRow.feedback_id == job.feedback_id,
                ObservationRow.restaurant_id == job.restaurant_id,
            )
        )
    )
    return bool(found)


async def count_llm_calls(session: AsyncSession, job: Claim) -> int:
    found = await session.scalar(
        select(func.count()).where(
            AiUsage.restaurant_id == job.restaurant_id,
            AiUsage.feedback_id == job.feedback_id,
            AiUsage.step == EXTRACTION_STEP,
        )
    )
    return found or 0


async def save_transcript(
    session: AsyncSession, job: Claim, heard: TranscriptionResult, provider: str, model: str
) -> None:
    seconds = Decimal(str(round(heard.audio_seconds, 2)))
    await update_if_mine(session, job, audio_seconds=seconds)
    await session.execute(
        insert_or_skip(TranscriptRow)
        .values(
            feedback_id=job.feedback_id,
            restaurant_id=job.restaurant_id,
            text=heard.transcript.text,
            language_code=heard.transcript.language_code,
            language_probability=heard.transcript.language_probability,
            provider=provider,
            model=model,
        )
        .on_conflict_do_nothing()
    )


async def save_analysis(
    session: AsyncSession, job: Claim, analysis: FeedbackAnalysis, prompt_version: str
) -> None:
    """The points and the status "done" are saved together or not at all."""
    await finish(session, job, "done", summary=analysis.summary)
    await replace_observations(
        session,
        restaurant_id=job.restaurant_id,
        feedback_id=job.feedback_id,
        feedback_at=job.created_at,
        points=analysis.observations,
        source="ai",
        prompt_version=prompt_version,
    )
