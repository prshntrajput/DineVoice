"""Sends a short text to a chat room of Slack or Discord."""

import logging

import httpx
from pydantic import SecretStr

MAX_WAIT_SECONDS = 10

logger = logging.getLogger(__name__)


class Webhook:
    def __init__(self, url: SecretStr | None, client: httpx.AsyncClient) -> None:
        # An empty line in .env is an empty text, and means the same as no line.
        self._url = url.get_secret_value() if url else ""
        self._client = client

    @property
    def has_address(self) -> bool:
        return self._url != ""

    async def send(self, text: str) -> bool:
        """The text is always in the log too. False = it did not arrive in the chat room."""
        logger.warning("alarm", extra={"text": text})
        if not self.has_address:
            return True
        try:
            # Slack reads "text", Discord reads "content", and both ignore the other one.
            answer = await self._client.post(
                self._url,
                json={"text": text, "content": text},
                timeout=MAX_WAIT_SECONDS,
            )
        except httpx.HTTPError as error:
            logger.error("alarm_not_sent", extra={"reason": type(error).__name__})
            return False
        if answer.is_success:
            return True
        logger.error("alarm_not_sent", extra={"reason": f"status {answer.status_code}"})
        return False
