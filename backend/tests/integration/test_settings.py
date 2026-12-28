"""The owner adds and removes managers and tablets. Real app, Postgres and Redis."""

import asyncio
from collections import Counter
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import RedisDsn
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.cookies import DEVICE_COOKIE, SESSION_COOKIE
from app.core.db import Database
from app.core.rate_limit import RateLimiter
from app.main import app
from app.modules.devices.service import CODE_LETTERS
from tests.integration.conftest import RestaurantForTest, error_code, from_ip, log_in

pytestmark = pytest.mark.anyio

MANAGER = {"email": "asha@example.com", "password": "a good password"}
TABLET = "10.0.0.7"


@pytest.fixture
async def boss(api: httpx.AsyncClient) -> httpx.AsyncClient:
    """The API client, logged in as the owner of "My Cafe"."""
    await log_in(api, "My Cafe", "owner@example.com", "owner")
    return api


# ---------- managers ----------


async def test_a_manager_works_until_the_owner_removes_them(boss: httpx.AsyncClient) -> None:
    added = await boss.post("/managers", json=MANAGER | {"email": "Asha@Example.com"})
    manager = added.json()
    assert (added.status_code, manager["email"]) == (201, "asha@example.com")
    assert (await boss.get("/managers")).json() == [manager]

    async with from_ip("10.0.0.2") as asha:
        assert (await asha.post("/auth/login", json=MANAGER)).json()["role"] == "manager"

        assert (await boss.delete(f"/managers/{manager['id']}")).status_code == 204

        assert (await asha.get("/auth/me")).status_code == 401
        assert (await asha.post("/auth/login", json=MANAGER)).status_code == 401
    assert (await boss.get("/managers")).json() == []
    assert (await boss.post("/managers", json=MANAGER)).status_code == 201  # and back again


async def test_an_email_belongs_to_one_person(boss: httpx.AsyncClient) -> None:
    async with from_ip("10.0.0.2") as other_boss:
        await log_in(other_boss, "Other Cafe", "other@example.com", "owner")
        for email in ("other@example.com", "Owner@Example.com"):
            taken = await boss.post("/managers", json=MANAGER | {"email": email})
            assert error_code(taken) == (409, "email_taken")
    assert (await boss.get("/managers")).json() == []


@pytest.mark.parametrize("change", [{"password": "short"}, {"email": "asha"}])
async def test_wrong_input_for_a_manager(boss: httpx.AsyncClient, change: dict[str, str]) -> None:
    assert error_code(await boss.post("/managers", json=MANAGER | change)) == (422, "bad_input")


async def test_owners_can_not_touch_other_restaurants_or_owners(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    async with from_ip("10.0.0.2") as other_boss:
        await log_in(other_boss, "Other Cafe", "other@example.com", "owner")
        manager = (await other_boss.post("/managers", json=MANAGER)).json()["id"]
        tablet = (await other_boss.post("/devices", json={"name": "Table 1"})).json()["id"]
        async with owner.connect() as connection:
            myself = await connection.scalar(
                text("SELECT id FROM users WHERE email = 'owner@example.com'")
            )

        for person in (manager, uuid4(), myself):
            answer = await boss.delete(f"/managers/{person}")
            assert error_code(answer) == (404, "manager_not_found")
        for device in (tablet, uuid4()):
            answer = await boss.delete(f"/devices/{device}")
            assert error_code(answer) == (404, "tablet_not_found")

        assert (await boss.get("/managers")).json() == (await boss.get("/devices")).json() == []
        assert len((await other_boss.get("/managers")).json()) == 1
        assert len((await other_boss.get("/devices")).json()) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO users (restaurant_id, email, password_hash, role)"
        " VALUES (:mine, 'x@example.com', 'x', 'owner')",
        "INSERT INTO users (restaurant_id, email, password_hash, role)"
        " VALUES (:other, 'x@example.com', 'x', 'manager')",
        "INSERT INTO devices (restaurant_id, name) VALUES (:other, 'x')",
    ],
)
async def test_the_database_refuses_too(
    database: Database, two_restaurants: tuple[RestaurantForTest, ...], statement: str
) -> None:
    mine, other = two_restaurants
    values = {"mine": mine.id} if ":mine" in statement else {"other": other.id}
    with pytest.raises(DBAPIError, match="row-level security"):
        async with database.for_restaurant(mine.id) as session:
            await session.execute(text(statement), values)


# ---------- tablets ----------


async def new_code(boss: httpx.AsyncClient, name: str = "Table 1") -> str:
    code: str = (await boss.post("/devices", json={"name": name})).json()["code"]
    return code


async def pair(tablet: httpx.AsyncClient, code: str) -> httpx.Response:
    return await tablet.post("/devices/pair", json={"code": code})


async def statuses(boss: httpx.AsyncClient) -> list[tuple[str, str]]:
    return [(t["name"], t["status"]) for t in (await boss.get("/devices")).json()]


async def test_pair_a_tablet_and_remove_it(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    answer = await boss.post("/devices", json={"name": "  Table 1 "})
    new = answer.json()
    assert (answer.status_code, new["works_for_minutes"]) == (201, 10)
    assert len(new["code"]) == 9 and set(new["code"]) <= {*CODE_LETTERS, "-"}
    assert await statuses(boss) == [("Table 1", "waiting")]

    async with from_ip(TABLET) as tablet:
        assert error_code(await tablet.get("/devices/me")) == (401, "not_paired")

        typed = new["code"].lower().replace("-", " ")  # as people type it
        paired = await pair(tablet, typed)
        me = paired.json()
        assert paired.status_code == 200
        assert (me["name"], me["restaurant"]) == ("Table 1", "My Cafe")
        assert await statuses(boss) == [("Table 1", "paired")]

        again = await tablet.get("/devices/me")
        assert again.json() == me
        cookie = again.headers["set-cookie"].lower()
        for rule in ("httponly", "secure", "samesite=lax", "max-age=34560000"):
            assert rule in cookie

        async with owner.connect() as connection:
            row: Any = (await connection.execute(text("SELECT * FROM devices"))).one()
        assert me["restaurant_id"] == str(row.restaurant_id)
        assert (row.pair_code_hash, row.pair_expires_at) == (None, None)
        assert tablet.cookies[DEVICE_COOKIE].encode() not in row.token_hash

        assert (await boss.delete(f"/devices/{new['id']}")).status_code == 204
        assert error_code(await tablet.get("/devices/me")) == (401, "not_paired")
        upload = await tablet.post("/feedback", files={"audio": b"x"})
        assert error_code(upload) == (401, "not_paired")
    assert await statuses(boss) == []


async def test_a_code_works_only_once(boss: httpx.AsyncClient) -> None:
    code = await new_code(boss)
    tablets = [from_ip(f"10.0.1.{n}") for n in range(10)]
    answers = await asyncio.gather(*(pair(tablet, code) for tablet in tablets))
    for tablet in tablets:
        await tablet.aclose()

    assert Counter(answer.status_code for answer in answers) == {200: 1, 422: 9}
    assert {error_code(a)[1] for a in answers if a.status_code == 422} == {"wrong_code"}


@pytest.mark.parametrize("too_late", ["pair_expires_at = now()", "is_active = false"])
async def test_an_old_code_is_refused(
    boss: httpx.AsyncClient, owner: AsyncEngine, too_late: str
) -> None:
    code = await new_code(boss)
    async with owner.begin() as connection:
        await connection.execute(text(f"UPDATE devices SET {too_late}"))  # noqa: S608
    async with from_ip(TABLET) as tablet:
        refused = await pair(tablet, code)
        assert error_code(refused) == (422, "wrong_code")
        assert "set-cookie" not in refused.headers
    if "expires" in too_late:
        assert await statuses(boss) == [("Table 1", "code_expired")]


async def test_codes_can_not_be_guessed(boss: httpx.AsyncClient) -> None:
    code = await new_code(boss)
    async with from_ip(TABLET) as attacker:
        answers = await asyncio.gather(*(pair(attacker, f"ABCD-EF{n}") for n in range(23, 43)))
        assert Counter(a.status_code for a in answers) == {422: 5, 429: 15}
        assert (await pair(attacker, code)).status_code == 429


async def test_without_redis_nobody_can_guess_a_code(boss: httpx.AsyncClient) -> None:
    code = await new_code(boss)
    app.state.devices._limiter = RateLimiter(RedisDsn("redis://localhost:1/0"))
    async with from_ip(TABLET) as tablet:
        assert error_code(await pair(tablet, code)) == (503, "limits_unavailable")


async def test_a_paired_tablet_can_not_open_the_dashboard(boss: httpx.AsyncClient) -> None:
    """The owner was logged in on the tablet and forgot to log out."""
    login = boss.cookies[SESSION_COOKIE]

    assert (await pair(boss, await new_code(boss))).status_code == 200

    assert SESSION_COOKIE not in boss.cookies
    assert (await boss.get("/devices")).status_code == 401
    boss.cookies.set(SESSION_COOKIE, login)
    assert (await boss.get("/auth/me")).status_code == 401


@pytest.mark.parametrize("name", ["", "   ", "x" * 51, "Table\x00"])
async def test_wrong_names_for_a_tablet(boss: httpx.AsyncClient, name: str) -> None:
    assert error_code(await boss.post("/devices", json={"name": name})) == (422, "bad_input")
