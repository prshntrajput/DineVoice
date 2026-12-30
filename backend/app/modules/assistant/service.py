"""A question of the owner goes in, an answer with its proof comes out."""

import asyncio
import logging
from datetime import UTC, datetime
from typing import cast
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.db import Database
from app.core.errors import OwnLimitReached, PermanentProviderError, TemporaryProviderError
from app.core.rate_limit import RateLimiter
from app.modules.analytics.queries import known_topics
from app.modules.assistant import repository
from app.modules.assistant.graph import MAX_STEPS, build_graph
from app.modules.assistant.nodes import AssistantNodes
from app.modules.assistant.schemas import Answer, Question
from app.modules.assistant.state import AssistantState
from app.modules.auth.service import KnownUser
from app.modules.restaurants.service import get_settings_of
from app.modules.usage.budget import DailyBudget

logger = logging.getLogger(__name__)

# The rest is so rare that the search has to find it.
MOST_TOPICS = 150
# The page waits 60 seconds. We must be the first to give up, so the owner gets our message.
MAX_SECONDS = 50


class Assistant:
    def __init__(
        self,
        database: Database,
        limiter: RateLimiter,
        nodes: AssistantNodes,
        budget: DailyBudget,
        max_seconds: float = MAX_SECONDS,
    ) -> None:
        self._database = database
        self._limiter = limiter
        self._graph = build_graph(nodes)
        self._budget = budget
        self._max_seconds = max_seconds

    async def ask(self, user: KnownUser, asked: Question, now: datetime | None = None) -> Answer:
        """Each question costs money. So without Redis, which counts them, nobody can ask."""
        await self._limiter.count("10/minute", "assistant", str(user.id))
        await self._limiter.count("200/day", "assistant", str(user.restaurant_id))
        await self._budget.check(user.restaurant_id)

        now = now or datetime.now(UTC)
        start = await self._prepare(user, asked, now)
        end = await self._run(start)
        answer = to_answer(end)
        async with self._database.for_restaurant(user.restaurant_id) as session:
            await repository.save_log(
                session,
                restaurant_id=user.restaurant_id,
                user_id=user.id,
                conversation_id=asked.conversation_id,
                question=asked.question,
                plan=end.get("plan"),
                outcome=answer.outcome,
                feedback_ids=unique([source.feedback_id for source in answer.sources]),
                asked_at=now,
            )
        return answer

    async def _prepare(self, user: KnownUser, asked: Question, now: datetime) -> AssistantState:
        zone = ZoneInfo((await get_settings_of(self._database, user.restaurant_id)).timezone)
        async with self._database.for_restaurant(user.restaurant_id) as session:
            topics = await known_topics(session, user.restaurant_id, MOST_TOPICS)
            earlier = await repository.last_questions(
                session, user.restaurant_id, user.id, asked.conversation_id
            )
        return {
            "restaurant_id": user.restaurant_id,
            "zone": zone,
            "today": now.astimezone(zone).date(),
            "question": asked.question,
            "earlier": earlier,
            "topics": topics,
            "problems": [],
            "tries": 0,
        }

    async def _run(self, start: AssistantState) -> AssistantState:
        """Whatever goes wrong with the AI, for the owner it is the same: not available now."""
        try:
            async with asyncio.timeout(self._max_seconds):
                end = await self._graph.ainvoke(start, {"recursion_limit": MAX_STEPS})
        except TimeoutError as error:
            logger.warning("assistant_too_slow", extra={"max_seconds": self._max_seconds})
            raise TemporaryProviderError("assistant_unavailable") from error
        except OwnLimitReached:
            raise  # nothing is broken, and the page can say when it works again
        except (TemporaryProviderError, PermanentProviderError) as error:
            logger.warning("assistant_unavailable", extra={"reason": error.code})
            raise TemporaryProviderError("assistant_unavailable") from error
        return cast(AssistantState, end)


def to_answer(end: AssistantState) -> Answer:
    plan = end.get("plan")
    answer = Answer(outcome=end["outcome"])
    if plan is None or plan.route == "not_about_feedback":
        return answer
    answer.from_day, answer.to_day = end["from_day"], end["to_day"]
    answer.numbers = end.get("numbers")
    answer.could_not_count = plan.route in ("numbers", "both") and not plan.can_count
    answer.points = end.get("points", [])
    answer.sources = end.get("sources", [])
    answer.no_reasons = plan.needs_search and not answer.sources
    return answer


def unique(ids: list[UUID]) -> list[UUID]:
    return list(dict.fromkeys(ids))
