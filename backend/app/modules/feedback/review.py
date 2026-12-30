"""What a manager can do when it did not work: correct the points, or let the AI try again."""

from uuid import UUID

from app.core.db import Database
from app.core.errors import BadInput, Conflict, NotFound
from app.core.text import has_only_latin_letters
from app.modules.auth.service import KnownUser
from app.modules.extraction.evidence import missing_evidence
from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.feedback import repository
from app.modules.feedback.jobs import ask_for_processing
from app.modules.feedback.observations import replace_observations
from app.modules.feedback.schemas import ReviewStatus
from app.providers.interfaces import JobQueue


class ReviewService:
    def __init__(self, database: Database, jobs: JobQueue) -> None:
        self._database = database
        self._jobs = jobs

    async def approve(
        self, user: KnownUser, feedback_id: UUID, corrected: FeedbackAnalysis
    ) -> ReviewStatus:
        # With points, the worker still has something to do with them. Without any point nothing
        # is left. Sending that to the worker would only ask the AI again, and never end.
        status: ReviewStatus = "queued" if corrected.observations else "done"

        async with self._database.for_restaurant(user.restaurant_id) as session:
            feedback = await repository.find_for_review(session, user.restaurant_id, feedback_id)
            if feedback is None:
                raise NotFound("feedback_not_found")
            if feedback.status != "needs_review":
                raise Conflict("already_reviewed")
            check_points(corrected, feedback.transcript or "")

            # Two managers can reach this line at the same moment. Postgres lets one of them win.
            won = await repository.approve(
                session, user.restaurant_id, feedback_id, status, corrected.summary
            )
            if not won:
                raise Conflict("already_reviewed")
            await replace_observations(
                session,
                restaurant_id=user.restaurant_id,
                feedback_id=feedback_id,
                feedback_at=feedback.created_at,
                points=corrected.observations,
                source="human",
            )
        if status == "queued":
            await ask_for_processing(self._jobs, user.restaurant_id, feedback_id)
        return status

    async def try_again(self, user: KnownUser, feedback_id: UUID) -> None:
        """For a feedback that failed, for example because Sarvam was down for hours."""
        async with self._database.for_restaurant(user.restaurant_id) as session:
            started = await repository.try_again(session, user.restaurant_id, feedback_id)
            feedback = await repository.find_for_review(session, user.restaurant_id, feedback_id)
        if feedback is None:
            raise NotFound("feedback_not_found")
        if not started:
            raise Conflict("not_failed" if feedback.status != "failed" else "audio_deleted")
        await ask_for_processing(self._jobs, user.restaurant_id, feedback_id)


def check_points(corrected: FeedbackAnalysis, transcript: str) -> None:
    """The same rules as for the AI. The dashboard promises that every quote was really said."""
    if missing_evidence(corrected, transcript):
        raise BadInput("evidence_not_in_transcript")
    for point in corrected.observations:
        for text in (point.aspect, point.observation):
            if not text.strip():
                raise BadInput("empty_text")
            if not has_only_latin_letters(text):
                raise BadInput("not_in_english")
