from uuid import UUID

from fastapi import APIRouter

from app.core.api import ErrorAnswer
from app.dependencies import CurrentUser, DatabaseDep
from app.modules.reports import reading
from app.modules.reports.schemas import ReportInList, WeeklyReport

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("", responses={401: {"model": ErrorAnswer}})
async def list_reports(user: CurrentUser, database: DatabaseDep) -> list[ReportInList]:
    """The newest week first, for one year."""
    return await reading.list_reports(database, user.restaurant_id)


@router.get(
    "/{report_id}", responses={status: {"model": ErrorAnswer} for status in (401, 404, 422)}
)
async def get_report(report_id: UUID, user: CurrentUser, database: DatabaseDep) -> WeeklyReport:
    return await reading.read_report(database, user.restaurant_id, report_id)
