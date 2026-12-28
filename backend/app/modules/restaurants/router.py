from fastapi import APIRouter

from app.core.api import ErrorAnswer
from app.dependencies import CurrentUser, DatabaseDep
from app.modules.restaurants import service
from app.modules.restaurants.schemas import MenuWords, RestaurantSettings

router = APIRouter(prefix="/restaurant", tags=["restaurant"])


@router.get("", responses={401: {"model": ErrorAnswer}})
async def get_restaurant(user: CurrentUser, database: DatabaseDep) -> RestaurantSettings:
    return await service.get_settings_of(database, user.restaurant_id)


@router.put(
    "/menu-words",
    status_code=204,
    responses={status: {"model": ErrorAnswer} for status in (401, 403, 422)},
)
async def change_menu_words(body: MenuWords, user: CurrentUser, database: DatabaseDep) -> None:
    await service.change_menu_words(database, user.restaurant_id, body.words)
