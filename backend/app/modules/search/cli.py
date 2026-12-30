"""Try the search from the command line. The owner's assistant will use the same search.

uv run python -m app.modules.search.cli "My Cafe" "drinks that were not hot enough"
uv run python -m app.modules.search.cli "My Cafe" "coffee" --sentiment negative --days 30
"""

import argparse
import asyncio
import sys
from datetime import date, timedelta
from typing import get_args

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import Database, create_engine
from app.core.errors import AppError
from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.points import PointFilter
from app.modules.restaurants.models import Restaurant
from app.modules.search.schemas import FoundPoint, SearchFilter
from app.modules.search.service import SearchService
from app.providers.gemini_embedder import create_embedder


async def find(restaurant: str, question: str, wanted: SearchFilter) -> list[FoundPoint] | None:
    """None means: there is no restaurant with this name."""
    settings = get_settings()
    engine = create_engine(settings.database_url)
    database = Database(engine)
    try:
        async with database.before_restaurant_is_known() as session:
            restaurant_id = await session.scalar(
                select(Restaurant.id).where(Restaurant.name == restaurant).limit(1)
            )
        if restaurant_id is None:
            return None
        service = SearchService(database, create_embedder(settings))
        return await service.find(restaurant_id, question, wanted)
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Find what customers said.")
    parser.add_argument("restaurant")
    parser.add_argument("question")
    parser.add_argument("--category", choices=get_args(Category))
    parser.add_argument("--sentiment", choices=get_args(Sentiment))
    parser.add_argument("--days", type=int, help="only the last days")
    args = parser.parse_args()

    from_day = date.today() - timedelta(days=args.days) if args.days else None
    categories = (args.category,) if args.category else ()
    wanted = SearchFilter(from_day=from_day, points=PointFilter(args.sentiment, categories))
    try:
        points = asyncio.run(find(args.restaurant, args.question, wanted))
    except AppError as error:
        print(f"The search does not work right now: {error.code}", file=sys.stderr)
        return 1
    if points is None:
        print("There is no restaurant with this name.", file=sys.stderr)
        return 1
    for point in points:
        print(f"{point.feedback_at:%d %b}  {point.sentiment:<9}{point.observation}")
        print(f'{"":<17}"{point.evidence}"')
    print(f"{len(points)} found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
