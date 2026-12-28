"""Slow on purpose: a thief with our database needs years to guess a good password."""

from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.tokens import new_token

# Each check needs 64 MB of memory. Without this, many logins at once could use up the server.
MAX_AT_ONCE = 4


class Passwords:
    def __init__(self) -> None:
        self._argon2 = PasswordHasher()
        self._places = CapacityLimiter(MAX_AT_ONCE)
        self._hash_of_nobody = self._argon2.hash(new_token())

    async def hash(self, password: str) -> str:
        return await to_thread.run_sync(self._argon2.hash, password, limiter=self._places)

    async def match(self, password: str, saved_hash: str | None) -> bool:
        """No saved hash means that this user does not exist. We do the same slow work anyway.

        If that answer came faster, anyone could find out which emails have an account.
        """
        right = await to_thread.run_sync(
            self._is_right, password, saved_hash or self._hash_of_nobody, limiter=self._places
        )
        return right and saved_hash is not None

    def _is_right(self, password: str, saved_hash: str) -> bool:
        try:
            return self._argon2.verify(saved_hash, password)
        except (VerificationError, InvalidHashError):
            return False
