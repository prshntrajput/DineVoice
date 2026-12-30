"""Logging in and out. Real app, Postgres and Redis."""

import asyncio
import re
from collections import Counter
from typing import Any

import httpx
import pytest
from pydantic import RedisDsn
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.cookies import SESSION_COOKIE
from app.core.db import Database
from app.core.rate_limit import RateLimiter
from app.main import app
from app.modules.auth.cli import add_user
from app.modules.auth.passwords import Passwords
from app.tables import User
from tests.integration.conftest import OWNER_URL, RestaurantForTest, error_code, from_ip, log_in

pytestmark = pytest.mark.anyio

EMAIL = "owner@example.com"
WEB_APP = "http://localhost:3000"


@pytest.fixture
async def password(api: httpx.AsyncClient) -> str:
    return await add_user(OWNER_URL, "My Cafe", EMAIL, "owner")


async def login(client: httpx.AsyncClient, password: str, email: str = EMAIL) -> httpx.Response:
    return await client.post("/auth/login", json={"email": email, "password": password})


async def test_log_in_and_be_known(
    api: httpx.AsyncClient, password: str, owner: AsyncEngine
) -> None:
    me = {"email": EMAIL, "role": "owner", "restaurant": "My Cafe"}

    response = await login(api, password, email="Owner@Example.com")

    assert (response.status_code, response.json()) == (200, me)
    assert (await api.get("/auth/me")).json() == me

    cookie = response.headers["set-cookie"].lower()
    for rule in ("httponly", "secure", "samesite=lax", "max-age=604800", "path=/"):
        assert rule in cookie
    token = api.cookies[SESSION_COOKIE]
    assert token not in response.text
    async with owner.connect() as connection:
        saved = await connection.scalar(text("SELECT token_hash FROM sessions"))
    assert token.encode() not in saved


async def test_every_refused_login_looks_the_same(
    api: httpx.AsyncClient, password: str, owner: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow_checks = []
    real_check = Passwords._is_right

    def count(self: Passwords, given: str, saved_hash: str) -> bool:
        slow_checks.append(saved_hash)
        return real_check(self, given, saved_hash)

    monkeypatch.setattr(Passwords, "_is_right", count)

    wrong_password = await login(api, "not the password")
    wrong_email = await login(api, password, email="nobody@example.com")
    async with owner.begin() as connection:
        await connection.execute(text("UPDATE users SET is_active = false"))
    switched_off = await login(api, password)

    for response in (wrong_password, wrong_email, switched_off):
        assert error_code(response) == (401, "wrong_login")
        assert "set-cookie" not in response.headers
    assert len(slow_checks) == 3  # an unknown email is not faster


async def test_after_logout_the_old_cookie_is_useless(
    api: httpx.AsyncClient, password: str
) -> None:
    async with from_ip("10.0.0.2") as phone:
        await login(phone, password)
        await login(api, password)
        stolen = api.cookies[SESSION_COOKIE]

        assert (await api.post("/auth/logout")).status_code == 204
        assert SESSION_COOKIE not in api.cookies
        api.cookies.set(SESSION_COOKIE, stolen)
        assert error_code(await api.get("/auth/me")) == (401, "not_logged_in")

        assert (await phone.get("/auth/me")).status_code == 200  # only this one login ended


async def change(client: httpx.AsyncClient, old: str, new: str) -> httpx.Response:
    return await client.post("/auth/password", json={"old_password": old, "new_password": new})


async def test_a_new_password_ends_all_other_logins(api: httpx.AsyncClient, password: str) -> None:
    async with from_ip("10.0.0.2") as thief:
        await login(thief, password)
        await login(api, password)

        assert (await change(api, password, "a much better one")).status_code == 204

        assert (await api.get("/auth/me")).status_code == 200
        assert (await thief.get("/auth/me")).status_code == 401
        assert (await login(thief, password)).status_code == 401
        assert (await login(thief, "a much better one")).status_code == 200


async def test_a_password_is_changed_only_with_the_old_one(
    api: httpx.AsyncClient, password: str
) -> None:
    assert (await change(api, password, "a much better one")).status_code == 401
    await login(api, password)
    assert error_code(await change(api, "wrong", "a much better one")) == (422, "wrong_password")
    assert error_code(await change(api, password, "too short")) == (422, "bad_input")
    assert (await login(api, password)).status_code == 200


async def test_the_old_password_loses_against_a_change_at_the_same_moment(
    api: httpx.AsyncClient, password: str, owner: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def changed_while_we_check(self: Passwords, given: str, saved: str | None) -> bool:
        async with owner.begin() as connection:
            await connection.execute(text("UPDATE users SET password_hash = 'new'"))
        return True

    monkeypatch.setattr(Passwords, "match", changed_while_we_check)
    assert error_code(await login(api, password)) == (401, "wrong_login")


async def test_guessing_stops_after_5_tries(api: httpx.AsyncClient, password: str) -> None:
    answers = await asyncio.gather(*(login(api, f"guess {n}") for n in range(30)))
    assert Counter(answer.status_code for answer in answers) == {401: 5, 429: 25}

    # The right password does not help now. The attacker must not learn that it was right.
    refused = await login(api, password)
    assert error_code(refused) == (429, "rate_limited")
    assert 1 <= int(refused.headers["retry-after"]) <= 60

    # A colleague on the same Wi-Fi can still log in.
    other = await add_user(OWNER_URL, "My Cafe", "manager@example.com", "manager")
    assert (await login(api, other, email="manager@example.com")).status_code == 200


async def test_many_computers_can_not_guess_one_password(
    api: httpx.AsyncClient, password: str
) -> None:
    codes: Counter[int] = Counter()
    for n in range(5):
        async with from_ip(f"10.0.0.{n}") as attacker:
            codes.update([(await login(attacker, "guess")).status_code for _ in range(5)])
    assert codes == {401: 20, 429: 5}


async def test_one_computer_can_not_try_many_people(api: httpx.AsyncClient) -> None:
    answers = await asyncio.gather(
        *(login(api, "12345678", email=f"person{n}@example.com") for n in range(40))
    )
    assert Counter(answer.status_code for answer in answers) == {401: 30, 429: 10}


async def test_without_redis_nobody_can_guess(api: httpx.AsyncClient, password: str) -> None:
    nothing_here = RateLimiter(RedisDsn("redis://localhost:1/0"))
    app.state.auth._limiter = nothing_here
    assert error_code(await login(api, password)) == (503, "limits_unavailable")


@pytest.mark.parametrize(
    "body",
    [
        '{"email": "owner@example.com"}',
        '{"email": "not an email", "password": "secretword"}',
        '{"email": "owner@example.com", "password": "secretword\\ud800"}',
        '{"email": "owner\\u0000@example.com", "password": "secretword"}',
        '{"email": "owner@example.com", "password": "secretword' + "x" * 200 + '"}',
        "[1, 2",
    ],
)
async def test_strange_input_is_refused_and_not_repeated(
    api: httpx.AsyncClient, password: str, body: str
) -> None:
    json = {"content-type": "application/json"}
    response = await api.post("/auth/login", content=body, headers=json)
    assert error_code(response) == (422, "bad_input")
    assert "secretword" not in response.text


async def test_other_websites_can_not_use_a_login(api: httpx.AsyncClient, password: str) -> None:
    for origin in ("https://evil.example", "null", "http://localhost:3000.evil.example", ""):
        refused = await api.post("/auth/logout", headers={"origin": origin})
        assert error_code(refused) == (403, "wrong_origin")
    assert (await api.post("/auth/logout", headers={"origin": WEB_APP})).status_code == 204


def routes() -> list[tuple[str, str]]:
    paths = app.openapi()["paths"]
    return [(method.upper(), path) for path, methods in paths.items() for method in methods]


OPEN_TO_ALL = {
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/devices/pair"),
}
ONLY_FOR_OWNERS = ("/api/v1/managers", "/api/v1/devices")
NOBODY = "00000000-0000-0000-0000-000000000000"


async def test_every_route_is_protected(api: httpx.AsyncClient) -> None:
    """Fails when someone adds a route later and forgets the login or the origin check."""
    assert len(routes()) >= 13
    for method, path in routes():
        url = "https://test" + re.sub(r"{\w+}", NOBODY, path)
        if (method, path) not in OPEN_TO_ALL:
            assert (await api.request(method, url, json={})).status_code == 401, path
        if method != "GET":
            evil = await api.request(method, url, json={}, headers={"origin": "https://evil"})
            assert error_code(evil) == (403, "wrong_origin"), path


async def test_a_manager_can_not_do_what_only_owners_may(api: httpx.AsyncClient) -> None:
    await log_in(api, "My Cafe", "manager@example.com", "manager")
    checked = 0
    for method, path in routes():
        if path.startswith(ONLY_FOR_OWNERS) and not path.endswith(("/pair", "/me")):
            url = "https://test" + re.sub(r"{\w+}", NOBODY, path)
            answer = await api.request(method, url, json={})
            assert error_code(answer) == (403, "only_owner"), (method, path)
            checked += 1
    assert checked == 6


async def test_a_restaurant_can_only_change_its_own_users(
    database: Database, two_restaurants: tuple[RestaurantForTest, ...], owner: AsyncEngine
) -> None:
    async with owner.begin() as connection:
        for number, restaurant in enumerate(two_restaurants):
            values: dict[str, Any] = {"id": restaurant.id, "email": f"{number}@example.com"}
            await connection.execute(
                text(
                    "INSERT INTO users (restaurant_id, email, password_hash, role)"
                    " VALUES (:id, :email, 'old', 'owner')"
                ),
                values,
            )
    async with database.for_restaurant(two_restaurants[0].id) as session:
        await session.execute(update(User).values(password_hash="new"))
    async with owner.connect() as connection:
        rows = await connection.execute(text("SELECT email, password_hash FROM users ORDER BY 1"))
        assert [tuple(row) for row in rows] == [("0@example.com", "new"), ("1@example.com", "old")]
