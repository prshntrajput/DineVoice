"""An owner who is logged in, and tries to reach the things of another restaurant.

The test finds all addresses with an ID by itself. So a new address is attacked too, on the day
when somebody writes it.
"""

import re
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.main import app
from tests.integration.conftest import RestaurantForTest, error_code

pytestmark = pytest.mark.anyio

CORRECTION = {"summary": "All is good.", "observations": []}


def addresses_with_an_id() -> list[tuple[str, str]]:
    paths: dict[str, dict[str, Any]] = app.openapi()["paths"]
    return [(verb.upper(), path) for path in paths if "{" in path for verb in paths[path]]


async def everything(owner: AsyncEngine, restaurant: RestaurantForTest) -> list[Any]:
    """All rows of one restaurant."""
    rows: list[Any] = []
    async with owner.connect() as connection:
        for table in ("feedback", "devices", "users", "reports", "transcripts", "observations"):
            query = f"SELECT * FROM {table} WHERE restaurant_id = :id ORDER BY 1"  # noqa: S608
            rows += (await connection.execute(text(query), {"id": restaurant.id})).all()
    return rows


async def test_no_address_reaches_another_restaurant(
    boss: httpx.AsyncClient,
    owner: AsyncEngine,
    two_restaurants: tuple[RestaurantForTest, RestaurantForTest],
) -> None:
    other = two_restaurants[1]
    async with owner.begin() as connection:
        await connection.execute(text("UPDATE feedback SET audio_key = 'audio/a'"))
        manager_id, report_id = uuid4(), uuid4()
        await connection.execute(
            text(
                "INSERT INTO users (id, restaurant_id, email, password_hash, role)"
                " VALUES (:id, :r, 'victim@example.com', 'x', 'manager')"
            ),
            {"id": manager_id, "r": other.id},
        )
        await connection.execute(
            text(
                "INSERT INTO reports (id, restaurant_id, period_start, period_end, facts,"
                " words_status) VALUES (:id, :r, '2026-12-07', '2026-12-13', '{}', 'too_few')"
            ),
            {"id": report_id, "r": other.id},
        )
    before = await everything(owner, other)
    # An address with a new kind of ID ends with a KeyError here. Then add its ID.
    ids = {
        "feedback_id": other.feedback_id,
        "device_id": other.device_id,
        "user_id": manager_id,
        "report_id": report_id,
    }

    for status in ("done", "failed", "needs_review"):  # each address works only for some of them
        async with owner.begin() as connection:
            await connection.execute(text("UPDATE feedback SET status = :s"), {"s": status})
        before = await everything(owner, other)
        for verb, path in addresses_with_an_id():
            url = "https://test" + re.sub(r"{(\w+)}", lambda found: str(ids[found[1]]), path)
            answer = await boss.request(verb, url, json=CORRECTION if verb == "PUT" else None)
            assert error_code(answer)[0] == 404, (verb, path)
    assert await everything(owner, other) == before
    assert len(addresses_with_an_id()) >= 8
