"""Makes a restaurant and a tablet for trying things out. Real pairing comes later.

uv run python -m app.modules.devices.cli "Test Cafe" --menu "paneer tikka, cold coffee"
"""

import argparse
import asyncio
import sys

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.tokens import hash_token, new_token
from app.modules.devices.models import Device
from app.modules.restaurants.models import Restaurant


async def add_tablet(database_url: str, restaurant: str, menu: list[str], tablet: str) -> str:
    """Uses the restaurant with this name, or makes it. Gives back the secret token."""
    token = new_token()
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            restaurant_id = await connection.scalar(
                select(Restaurant.id).where(Restaurant.name == restaurant).limit(1)
            ) or await connection.scalar(
                insert(Restaurant)
                .values(name=restaurant, stt_keyterms=menu)
                .returning(Restaurant.id)
            )
            await connection.execute(
                insert(Device).values(
                    restaurant_id=restaurant_id, name=tablet, token_hash=hash_token(token)
                )
            )
    finally:
        await engine.dispose()
    return token


def main() -> int:
    parser = argparse.ArgumentParser(description="Make a tablet for trying things out.")
    parser.add_argument("restaurant")
    parser.add_argument("--menu", default="", help="dish names for a new restaurant, with commas")
    parser.add_argument("--tablet", default="Test tablet")
    args = parser.parse_args()

    # The app's own database user may not add tablets, so this needs the owner.
    database_url = get_settings().migration_database_url
    if database_url is None:
        print("Set MIGRATION_DATABASE_URL first. See .env.example", file=sys.stderr)
        return 1

    menu = [word.strip() for word in args.menu.split(",") if word.strip()]
    token = asyncio.run(add_tablet(str(database_url), args.restaurant, menu, args.tablet))
    print(f"Tablet token (we save only its hash, so you see it only now):\n{token}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
