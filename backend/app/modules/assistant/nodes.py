"""What each step of the graph does. The order of the steps is in graph.py."""

from app.core.db import Database
from app.modules.assistant import numbers, planner, writer
from app.modules.assistant.plan import days_of, find_plan_problems
from app.modules.assistant.planner import Planner
from app.modules.assistant.schemas import AnswerPoint, Outcome, Source
from app.modules.assistant.state import AssistantState
from app.modules.assistant.writer import AnswerWriter, find_answer_problems
from app.modules.search.schemas import SearchFilter
from app.modules.search.service import SearchService
from app.modules.usage.meter import UsageMeter, UsageTable


class AssistantNodes:
    def __init__(
        self, database: Database, planner: Planner, search: SearchService, writer: AnswerWriter
    ) -> None:
        self._database = database
        self._planner = planner
        self._search = search
        self._writer = writer

    async def understand(self, state: AssistantState) -> AssistantState:
        message = planner.build_message(
            state["question"], state["topics"], state["earlier"], state["today"], state["problems"]
        )
        answer = await self._planner.ask_once(message, self._usage(state))
        return {"plan_answer": answer, "tries": state["tries"] + 1}

    async def check_plan(self, state: AssistantState) -> AssistantState:
        answer = state["plan_answer"]
        problems = find_plan_problems(answer, state["topics"], state["today"])
        if problems or answer.value is None:
            return {"problems": problems, "outcome": "not_understood"}
        plan = answer.value
        from_day, to_day = days_of(plan, state["today"])
        return {
            "plan": plan,
            "from_day": from_day,
            "to_day": to_day,
            "problems": [],
            "tries": 0,  # from here on, it counts the tries of the text
            "outcome": "answered" if plan.route != "not_about_feedback" else "not_about_feedback",
        }

    async def count(self, state: AssistantState) -> AssistantState:
        counted = await numbers.count(
            self._database,
            state["restaurant_id"],
            state["zone"],
            state["plan"],
            state["from_day"],
            state["to_day"],
        )
        nobody = counted.now.matching == 0 and not state["plan"].needs_search
        return {"numbers": counted, "outcome": "no_feedback" if nobody else "answered"}

    async def search(self, state: AssistantState) -> AssistantState:
        plan = state["plan"]
        wanted = SearchFilter(
            from_day=state["from_day"], to_day=state["to_day"], points=plan.points_to_search
        )
        if plan.search_text:
            found = await self._search.find(state["restaurant_id"], plan.search_text, wanted)
        else:
            found = await self._search.overview(state["restaurant_id"], wanted)
        sources = [
            Source(number=number, **point.model_dump(include=set(Source.model_fields)))
            for number, point in enumerate(found, start=1)
        ]
        return {"sources": sources, "outcome": "answered" if sources else nothing_found(state)}

    async def write(self, state: AssistantState) -> AssistantState:
        message = writer.build_message(
            state["plan"].full_question, state["sources"], state["problems"]
        )
        answer = await self._writer.ask_once(message, self._usage(state))
        return {"text_answer": answer, "tries": state["tries"] + 1}

    async def check_text(self, state: AssistantState) -> AssistantState:
        answer = state["text_answer"]
        problems = find_answer_problems(answer, state["sources"])
        if problems or answer.value is None:
            return {"problems": problems, "outcome": "only_sources"}
        if not answer.value.answers_question:
            # The search always finds the closest points. The AI has read them, and none fits.
            return {"problems": [], "sources": [], "outcome": nothing_found(state)}
        points = [AnswerPoint(**point.model_dump()) for point in answer.value.points]
        return {"problems": [], "points": points, "outcome": "answered"}

    def _usage(self, state: AssistantState) -> UsageMeter:
        return UsageMeter(UsageTable(self._database, state["restaurant_id"]))


def nothing_found(state: AssistantState) -> Outcome:
    """Without reasons, a number alone is still an answer."""
    has_number = "numbers" in state and state["numbers"].now.matching > 0
    return "answered" if has_number else "no_feedback"
