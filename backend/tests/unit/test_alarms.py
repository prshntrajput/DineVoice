"""When does somebody get a message? At once, then every hour, and once when it is solved."""

import httpx
import pytest
from pydantic import SecretStr

from app.modules.monitoring.alarms import Alarms
from app.modules.monitoring.checks import Problem
from app.providers.webhook import Webhook
from tests.conftest import Logs

pytestmark = pytest.mark.anyio

QUEUE = Problem("queue_too_long", "3 recordings wait")
REDIS = Problem("redis_down", "Redis does not answer")


class Phone:
    """Gets the messages, and has its own clock."""

    def __init__(self) -> None:
        self.messages: list[str] = []
        self.has_network = True
        self.minute = 0
        self.alarms = Alarms(self.send, clock=lambda: self.minute * 60)

    async def send(self, text: str) -> bool:
        if self.has_network:
            self.messages.append(text)
        return self.has_network

    async def minutes(self, count: int, *problems: Problem, saw_everything: bool = True) -> None:
        for _ in range(count):
            await self.alarms.update(list(problems), saw_everything)
            self.minute += 1


@pytest.fixture
def phone() -> Phone:
    return Phone()


async def test_a_problem_is_told_at_once_and_then_every_hour(phone: Phone) -> None:
    await phone.minutes(60, QUEUE)
    assert phone.messages == ["Problem: 3 recordings wait"]
    await phone.minutes(1, Problem("queue_too_long", "50 recordings wait"))
    assert phone.messages[1:] == ["Problem: 50 recordings wait"]  # with the newest numbers


async def test_it_says_when_it_is_solved(phone: Phone) -> None:
    await phone.minutes(1, QUEUE)
    await phone.minutes(4)
    assert len(phone.messages) == 1
    await phone.minutes(30)
    assert phone.messages[1:] == ["Solved. It was: 3 recordings wait"]
    await phone.minutes(1, QUEUE)
    assert phone.messages[2:] == ["Problem: 3 recordings wait"]  # later it is a new problem


async def test_a_problem_that_comes_and_goes_is_one_problem(phone: Phone) -> None:
    for _ in range(10):
        await phone.minutes(1, QUEUE)
        await phone.minutes(3)
    assert len(phone.messages) == 1


async def test_two_problems_are_two_messages(phone: Phone) -> None:
    await phone.minutes(1, QUEUE)
    await phone.minutes(7, REDIS)
    assert phone.messages == [
        "Problem: 3 recordings wait",
        "Problem: Redis does not answer",
        "Solved. It was: 3 recordings wait",
    ]


async def test_nothing_is_solved_while_we_are_blind(phone: Phone) -> None:
    await phone.minutes(1, QUEUE)
    await phone.minutes(20, saw_everything=False)
    assert len(phone.messages) == 1


async def test_a_lost_message_is_sent_again(phone: Phone) -> None:
    phone.has_network = False
    await phone.minutes(3, QUEUE)
    phone.has_network = True
    await phone.minutes(3, QUEUE)
    assert phone.messages == ["Problem: 3 recordings wait"]
    phone.has_network = False
    await phone.minutes(10)
    phone.has_network = True
    await phone.minutes(3)
    assert phone.messages[1:] == ["Solved. It was: 3 recordings wait"]


# ---------- the message itself ----------

SECRET_URL = "https://chat.example.com/hooks/secret-part"


async def send(
    answer: httpx.Response | Exception, url: str | None = SECRET_URL
) -> tuple[bool, str]:
    sent = []

    def chat_room(request: httpx.Request) -> httpx.Response:
        sent.append(request.content.decode())
        if isinstance(answer, Exception):
            raise answer
        return answer

    async with httpx.AsyncClient(transport=httpx.MockTransport(chat_room)) as client:
        worked = await Webhook(None if url is None else SecretStr(url), client).send(
            "Redis is down"
        )
    return worked, "".join(sent)


async def test_slack_and_discord_both_understand_it() -> None:
    worked, sent = await send(httpx.Response(204))
    assert worked
    assert sent == '{"text":"Redis is down","content":"Redis is down"}'


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.ConnectError("no network")])
async def test_the_chat_room_does_not_answer(
    logs: Logs, answer: httpx.Response | Exception
) -> None:
    worked, _ = await send(answer)
    assert not worked
    assert logs.of("alarm")[0]["text"] == "Redis is down"  # so it is at least in the log
    assert logs.of("alarm_not_sent")
    assert "secret-part" not in logs.text


@pytest.mark.parametrize("url", [None, ""])
async def test_without_a_chat_room_it_is_only_in_the_log(logs: Logs, url: str | None) -> None:
    assert await send(httpx.Response(204), url=url) == (True, "")
    assert logs.of("alarm")[0]["text"] == "Redis is down"
