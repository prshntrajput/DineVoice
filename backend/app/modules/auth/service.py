"""Who is using the dashboard, and for which restaurant? Login with a password comes later."""

from dataclasses import dataclass
from uuid import UUID

from app.core.db import Database
from app.core.errors import NotLoggedIn
from app.core.tokens import hash_token
from app.modules.auth import repository


@dataclass(frozen=True)
class KnownUser:
    id: UUID
    restaurant_id: UUID
    role: str


class AuthService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def recognize(self, token: str | None) -> KnownUser:
        """The only place where a user gets their restaurant. It never comes from the request."""
        if not token:
            raise NotLoggedIn("not_logged_in")
        async with self._database.before_restaurant_is_known() as session:
            user = await repository.find_logged_in_user(session, hash_token(token))
        if user is None:
            raise NotLoggedIn("not_logged_in")
        return KnownUser(user.id, user.restaurant_id, user.role)
