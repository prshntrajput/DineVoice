from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db import Database
from app.modules.restaurants.models import Restaurant


async def get_menu_words(database: Database, restaurant_id: UUID) -> list[str]:
    """Dish names that help the speech model."""
    async with database.for_restaurant(restaurant_id) as session:
        words = await session.scalar(
            select(Restaurant.stt_keyterms).where(Restaurant.id == restaurant_id)
        )
    return words or []


async def get_name(database: Database, restaurant_id: UUID) -> str:
    async with database.for_restaurant(restaurant_id) as session:
        name = await session.scalar(select(Restaurant.name).where(Restaurant.id == restaurant_id))
    return name or ""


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
