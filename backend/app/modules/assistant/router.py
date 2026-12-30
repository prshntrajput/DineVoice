from fastapi import APIRouter

from app.core.api import ErrorAnswer
from app.dependencies import AssistantDep, CurrentUser
from app.modules.assistant.schemas import Answer, Question

router = APIRouter(
    prefix="/assistant",
    tags=["assistant"],
    responses={status: {"model": ErrorAnswer} for status in (401, 422, 429, 503)},
)


@router.post("/ask")
async def ask(question: Question, user: CurrentUser, assistant: AssistantDep) -> Answer:
    """The restaurant comes from the login. Nothing in the question can change it."""
    return await assistant.ask(user, question)
