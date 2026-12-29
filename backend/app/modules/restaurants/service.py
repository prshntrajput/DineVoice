from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db import Database
from app.modules.restaurants.models import Restaurant
from app.modules.restaurants.schemas import RestaurantSettings


async def get_settings_of(database: Database, restaurant_id: UUID) -> RestaurantSettings:
    async with database.for_restaurant(restaurant_id) as session:
        row = await session.execute(
            select(Restaurant.name, Restaurant.timezone, Restaurant.stt_keyterms).where(
                Restaurant.id == restaurant_id
            )
        )
    name, timezone, menu_words = row.one()
    return RestaurantSettings(name=name, timezone=timezone, menu_words=menu_words)


async def list_restaurant_ids(database: Database) -> list[UUID]:
    """All of them, for jobs that every restaurant needs. No customer data is read here."""
    async with database.before_restaurant_is_known() as session:
        return list(await session.scalars(select(Restaurant.id).order_by(Restaurant.id)))


async def change_menu_words(database: Database, restaurant_id: UUID, words: list[str]) -> None:
    """Dish names that help the speech model. They work from the next recording on."""
    async with database.for_restaurant(restaurant_id) as session:
        await session.execute(
            update(Restaurant).where(Restaurant.id == restaurant_id).values(stt_keyterms=words)
        )


async def find_or_add_restaurant(
    connection: AsyncConnection, name: str, menu: list[str] | None = None
) -> UUID:
    """For our small commands. The connection must belong to the owner of the tables."""
    found = await connection.scalar(select(Restaurant.id).where(Restaurant.name == name).limit(1))
    if found:
        return found
    added = await connection.execute(
        insert(Restaurant).values(name=name, stt_keyterms=menu or []).returning(Restaurant.id)
    )
    return added.scalar_one()
