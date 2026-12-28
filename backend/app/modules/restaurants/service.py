from uuid import UUID

from sqlalchemy import select

from app.core.db import Database
from app.modules.restaurants.models import Restaurant


async def get_menu_words(database: Database, restaurant_id: UUID) -> list[str]:
    """Dish names that help the speech model."""
    async with database.for_restaurant(restaurant_id) as session:
        words = await session.scalar(
            select(Restaurant.stt_keyterms).where(Restaurant.id == restaurant_id)
        )
    return words or []
