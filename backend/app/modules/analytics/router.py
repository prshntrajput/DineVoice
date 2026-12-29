from typing import Annotated

from fastapi import APIRouter, Query

from app.core.api import ErrorAnswer
from app.dependencies import CurrentUser, DatabaseDep
from app.modules.analytics import service
from app.modules.analytics.schemas import Summary, Trend, TrendFilter

router = APIRouter(
    prefix="/analytics",
    tags=["analytics"],
    responses={status: {"model": ErrorAnswer} for status in (401, 422)},
)


@router.get("/summary")
async def get_summary(
    user: CurrentUser, database: DatabaseDep, days: Annotated[int, Query(ge=1, le=90)] = 7
) -> Summary:
    """The last days with today, and the same number of days before."""
    return await service.summary(database, user.restaurant_id, days)


@router.get("/trend")
async def get_trend(
    wanted: Annotated[TrendFilter, Query()], user: CurrentUser, database: DatabaseDep
) -> Trend:
    """One entry for each day, also for days without feedback."""
    return await service.trend(database, user.restaurant_id, wanted)
