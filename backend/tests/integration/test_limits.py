"""Too many and too big requests. Redis counts, so all API servers share the same numbers."""

import asyncio
from collections import Counter
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import RedisDsn
from redis.asyncio import Redis

from app.core.errors import TooManyRequests
from app.core.rate_limit import RateLimiter
from app.main import app
from tests.integration.conftest import error_code, from_ip, log_in
from tests.integration.test_upload import connect, send

pytestmark = pytest.mark.anyio


@pytest.fixture
async def limiter(redis: Redis) -> AsyncIterator[RateLimiter]:
    limiter = RateLimiter(redis_address(redis))
    yield limiter
    await limiter.close()


def redis_address(redis: Redis) -> RedisDsn:
    options = redis.connection_pool.connection_kwargs
    return RedisDsn(f"redis://{options['host']}:{options['port']}/{options['db']}")


async def test_the_11th_upload_of_a_tablet_waits(api: httpx.AsyncClient) -> None:
    await connect(api, "Table 1")
    answers = await asyncio.gather(*(send(api) for _ in range(12)))
    assert Counter(answer.status_code for answer in answers) == {202: 10, 429: 2}
    refused = await send(api)
    assert error_code(refused) == (429, "rate_limited")
    assert 1 <= int(refused.headers["retry-after"]) <= 60

    async with from_ip("127.0.0.1") as second:  # the same Wi-Fi, another tablet
        await connect(second, "Table 2")
        assert (await send(second)).status_code == 202


async def test_a_refused_upload_is_not_read(api: httpx.AsyncClient) -> None:
    await connect(api, "Table 1")
    await asyncio.gather(*(send(api) for _ in range(10)))

    async def endless() -> AsyncIterator[bytes]:
        raise AssertionError("somebody read the file")
        yield b""

    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    refused = await api.post("/feedback", content=endless(), headers=headers)
    assert error_code(refused) == (429, "rate_limited")


async def test_the_limits_of_a_day(limiter: RateLimiter) -> None:
    device, restaurant = uuid4(), uuid4()
    counts: list[tuple[str, str, UUID]] = [("2/day", "a", device), ("3/day", "b", restaurant)]
    await limiter.count_if_possible(*counts)
    await limiter.count_if_possible(*counts)
    with pytest.raises(TooManyRequests):  # the tablet has used up its own day
        await limiter.count_if_possible(*counts)
    # The refused one was not counted for the restaurant, so another tablet still has one left.
    await limiter.count_if_possible(("2/day", "a", uuid4()), counts[1])
    with pytest.raises(TooManyRequests):
        await limiter.count_if_possible(("2/day", "a", uuid4()), counts[1])


async def test_two_api_servers_share_one_counter(limiter: RateLimiter, redis: Redis) -> None:
    other_server = RateLimiter(redis_address(redis))
    who = str(uuid4())
    results = await asyncio.gather(
        *(one.count("10/minute", "x", who) for one in (limiter, other_server) for _ in range(15)),
        return_exceptions=True,
    )
    assert results.count(None) == 10
    await other_server.close()


async def test_without_redis_uploads_and_the_dashboard_work(api: httpx.AsyncClient) -> None:
    async with from_ip("10.0.0.2") as owner:
        await log_in(owner, "My Cafe", "owner@example.com", "owner")
        await connect(api, "Table 1")
        app.state.limiter = RateLimiter(RedisDsn("redis://localhost:1/0"))
        assert (await send(api)).status_code == 202
        assert (await owner.get("/analytics/summary")).status_code == 200


async def test_one_person_has_one_limit_for_all_pages(boss: httpx.AsyncClient) -> None:
    pages = ["/feedback", "/restaurant", "/analytics/summary", "/reports"] * 32
    answers = await asyncio.gather(*(boss.get(page) for page in pages))
    codes = Counter(answer.status_code for answer in answers)
    assert codes[200] in range(115, 121) and codes[429] == 128 - codes[200]

    async with from_ip("10.0.0.2") as manager:
        await log_in(manager, "My Cafe", "manager@example.com", "manager")
        assert (await manager.get("/feedback")).status_code == 200


@pytest.mark.parametrize("says_its_size", [True, False])
async def test_a_huge_request_is_stopped_early(api: httpx.AsyncClient, says_its_size: bool) -> None:
    sent = 0

    async def pieces() -> AsyncIterator[bytes]:
        nonlocal sent
        for _ in range(10_000):
            sent += 1
            yield b"x" * 10_000

    headers = {"Content-Type": "application/json"}
    if says_its_size:
        headers["Content-Length"] = "100000000"
    answer = await api.post("/auth/login", content=pieces(), headers=headers)
    assert answer.status_code == 413
    assert answer.json()["error"]["request_id"]
    assert sent < 20
