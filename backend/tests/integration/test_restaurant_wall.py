"""One restaurant must never see or change the data of another one.

The queries here have no restaurant filter, on purpose. Postgres itself must hide the rows.
"""

from uuid import uuid4

import pytest
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import Database
from app.tables import (
    AiUsage,
    AssistantLog,
    Base,
    Embedding,
    Feedback,
    ObservationRow,
    Report,
    TranscriptRow,
)
from tests.integration.conftest import RestaurantForTest

pytestmark = pytest.mark.anyio

Two = tuple[RestaurantForTest, RestaurantForTest]
PROTECTED = [Feedback, TranscriptRow, ObservationRow, AiUsage, Report, Embedding, AssistantLog]


@pytest.mark.parametrize("table", PROTECTED)
async def test_a_restaurant_sees_only_its_own_rows(
    database: Database, two_restaurants: Two, table: type[Base]
) -> None:
    mine, _ = two_restaurants
    async with database.for_restaurant(mine.id) as session:
        found = await session.scalars(select(table.__table__.c.restaurant_id))
        assert found.all() == [mine.id]


@pytest.mark.parametrize("table", PROTECTED)
async def test_a_forgotten_restaurant_shows_nothing(
    database: Database, two_restaurants: Two, table: type[Base]
) -> None:
    async with database.before_restaurant_is_known() as session:
        assert await session.scalar(select(func.count()).select_from(table)) == 0


async def test_the_next_transaction_does_not_get_the_old_restaurant(
    database: Database, two_restaurants: Two
) -> None:
    async with database.for_restaurant(two_restaurants[0].id) as session:
        connection = await session.scalar(select(func.pg_backend_pid()))
    async with database.before_restaurant_is_known() as session:
        # Without the same connection, this test would prove nothing.
        assert await session.scalar(select(func.pg_backend_pid())) == connection
        assert await session.scalar(select(func.count()).select_from(Feedback)) == 0


async def test_changing_or_deleting_reaches_only_own_rows(
    database: Database, owner: AsyncEngine, two_restaurants: Two
) -> None:
    mine, other = two_restaurants
    async with database.for_restaurant(mine.id) as session:
        await session.execute(update(Feedback).values(status="failed"))
        await session.execute(delete(ObservationRow))

    async with owner.connect() as connection:
        rows = await connection.execute(select(Feedback.restaurant_id, Feedback.status))
        assert {row.restaurant_id: row.status for row in rows} == {
            mine.id: "failed",
            other.id: "queued",
        }
        left = await connection.scalars(select(ObservationRow.restaurant_id))
        assert left.all() == [other.id]


async def test_a_row_for_another_restaurant_is_refused(
    database: Database, two_restaurants: Two
) -> None:
    mine, other = two_restaurants
    # inline() = no RETURNING. With it, the rule for reading would also block the row,
    # and the test would pass even if the rule for writing was gone.
    new_row = insert(Feedback).values(new_feedback(other.id, other.device_id)).inline()
    with pytest.raises(DBAPIError, match="row-level security"):
        async with database.for_restaurant(mine.id) as session:
            await session.execute(new_row)


async def test_a_row_can_not_move_to_another_restaurant(
    database: Database, two_restaurants: Two
) -> None:
    mine, other = two_restaurants
    move = update(Feedback).values(restaurant_id=other.id, device_id=other.device_id)
    with pytest.raises(DBAPIError, match="row-level security"):
        async with database.for_restaurant(mine.id) as session:
            await session.execute(delete(TranscriptRow))
            await session.execute(delete(ObservationRow))
            await session.execute(move)


async def test_a_tablet_of_another_restaurant_is_refused(
    database: Database, two_restaurants: Two
) -> None:
    mine, other = two_restaurants
    with pytest.raises(IntegrityError, match="fk_feedback_device_id_restaurant_id"):
        async with database.for_restaurant(mine.id) as session:
            await session.execute(insert(Feedback).values(new_feedback(mine.id, other.device_id)))


async def test_every_table_with_a_restaurant_has_the_wall(owner: AsyncEngine) -> None:
    """Fails when someone adds a table later and forgets Row Level Security."""
    async with owner.connect() as connection:
        open_tables = await connection.scalars(
            text(
                "SELECT c.relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
                " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
                " AND a.attname = 'restaurant_id' AND NOT c.relrowsecurity"
            )
        )
        assert set(open_tables) == set()


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE feedback DISABLE ROW LEVEL SECURITY",
        "DROP TABLE feedback",
        "CREATE TABLE mine (id int)",
        "UPDATE ai_usage SET cost_inr = 0",
        "UPDATE reports SET facts = '{}'",
        "UPDATE embeddings SET model = 'x'",
        "UPDATE assistant_logs SET question = 'x'",
        "INSERT INTO devices (restaurant_id, name) VALUES (gen_random_uuid(), 'x')",
        "UPDATE devices SET restaurant_id = gen_random_uuid()",
        "UPDATE restaurants SET name = 'x'",
        "UPDATE users SET role = 'owner'",
        "UPDATE users SET restaurant_id = gen_random_uuid()",
        "UPDATE sessions SET expires_at = now() + interval '1 year'",
    ],
)
async def test_the_app_user_can_not_break_the_wall(database: Database, statement: str) -> None:
    with pytest.raises(DBAPIError, match="must be owner|permission denied|row-level security"):
        async with database.before_restaurant_is_known() as session:
            await session.execute(text(statement))


async def test_a_restaurant_can_only_change_its_own_menu(
    database: Database, owner: AsyncEngine, two_restaurants: Two
) -> None:
    mine, _ = two_restaurants
    async with database.for_restaurant(mine.id) as session:
        await session.execute(text("UPDATE restaurants SET stt_keyterms = '{ghee}'"))
    async with owner.connect() as connection:
        changed = await connection.scalars(
            text("SELECT id FROM restaurants WHERE stt_keyterms = '{ghee}'")
        )
        assert changed.all() == [mine.id]


async def test_an_error_undoes_the_whole_transaction(
    database: Database, owner: AsyncEngine, two_restaurants: Two
) -> None:
    mine, _ = two_restaurants
    with pytest.raises(RuntimeError):
        async with database.for_restaurant(mine.id) as session:
            await session.execute(update(Feedback).values(status="done"))
            raise RuntimeError
    async with owner.connect() as connection:
        assert set(await connection.scalars(select(Feedback.status))) == {"queued"}


async def test_an_sql_error_does_not_show_customer_words(
    database: Database, two_restaurants: Two
) -> None:
    mine, _ = two_restaurants
    with pytest.raises(IntegrityError) as caught:
        async with database.for_restaurant(mine.id) as session:
            await session.execute(
                insert(ObservationRow).values(
                    restaurant_id=mine.id,
                    feedback_id=mine.feedback_id,
                    category="not_a_category",
                    aspect="dal",
                    sentiment="negative",
                    observation="private words",
                    evidence="private words",
                    feedback_at=func.now(),
                )
            )
    assert "private words" not in str(caught.value)


def new_feedback(restaurant_id: object, device_id: object) -> dict[str, object]:
    return {
        "restaurant_id": restaurant_id,
        "device_id": device_id,
        "client_submission_id": uuid4(),
        "consent_version": "v1",
    }
