"""Saves what the AI made. Every function first checks that we still own the job."""

from decimal import Decimal

from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as insert_or_skip
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.feedback.models import ObservationRow, TranscriptRow
from app.modules.pipeline.claims import Claim, finish, update_if_mine
from app.modules.transcription.service import TranscriptionResult


async def load_transcript(session: AsyncSession, job: Claim) -> str | None:
    return await session.scalar(
        select(TranscriptRow.text).where(
            TranscriptRow.feedback_id == job.feedback_id,
            TranscriptRow.restaurant_id == job.restaurant_id,
        )
    )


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


async def save_observations(
    session: AsyncSession, job: Claim, analysis: FeedbackAnalysis, prompt_version: str
) -> None:
    """Old points out, new points in, status done. All together or nothing."""
    await finish(session, job, "done", summary=analysis.summary)
    await session.execute(
        delete(ObservationRow).where(
            ObservationRow.feedback_id == job.feedback_id,
            ObservationRow.restaurant_id == job.restaurant_id,
        )
    )
    if analysis.observations:
        await session.execute(
            insert(ObservationRow),
            [
                {
                    "restaurant_id": job.restaurant_id,
                    "feedback_id": job.feedback_id,
                    "prompt_version": prompt_version,
                    "feedback_at": job.created_at,
                    **point.model_dump(),
                }
                for point in analysis.observations
            ],
        )
