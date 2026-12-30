from fastapi import APIRouter

from app.core.api import ErrorAnswer
from app.dependencies import BudgetDep, CurrentOwner, CurrentUser, DatabaseDep
from app.modules.usage.reading import ai_cost, ai_today
from app.modules.usage.schemas import AiCost, AiToday

router = APIRouter(prefix="/usage", tags=["usage"], responses={401: {"model": ErrorAnswer}})


@router.get("", responses={403: {"model": ErrorAnswer}})
async def get_ai_cost(user: CurrentOwner, database: DatabaseDep, budget: BudgetDep) -> AiCost:
    """What the AI costs this month, for each kind of work."""
    return await ai_cost(database, budget, user.restaurant_id)


@router.get("/today")
async def get_ai_today(user: CurrentUser, database: DatabaseDep, budget: BudgetDep) -> AiToday:
    """Does the AI still work today, or do recordings wait for tomorrow?"""
    return await ai_today(database, budget, user.restaurant_id)
