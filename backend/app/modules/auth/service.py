"""Who is using the dashboard, and for which restaurant?"""

from dataclasses import dataclass
from datetime import timedelta
from typing import cast
from uuid import UUID

from app.core.db import Database
from app.core.errors import BadInput, NotLoggedIn
from app.core.rate_limit import RateLimiter
from app.core.tokens import hash_token, new_token
from app.modules.auth import repository
from app.modules.auth.models import Role, User
from app.modules.auth.passwords import Passwords
from app.modules.auth.schemas import Me
from app.modules.restaurants.service import get_settings_of

LOGIN_LASTS = timedelta(days=7)


@dataclass(frozen=True)
class KnownUser:
    id: UUID
    restaurant_id: UUID
    email: str
    role: Role


def known(user: User) -> KnownUser:
    return KnownUser(user.id, user.restaurant_id, user.email, cast(Role, user.role))


class AuthService:
    def __init__(self, database: Database, limiter: RateLimiter, passwords: Passwords) -> None:
        self._database = database
        self._limiter = limiter
        self._passwords = passwords

    async def recognize(self, token: str | None) -> KnownUser:
        """The only place where a user gets their restaurant. It never comes from the request."""
        if not token:
            raise NotLoggedIn("not_logged_in")
        async with self._database.before_restaurant_is_known() as session:
            user = await repository.find_logged_in_user(session, hash_token(token))
        if user is None:
            raise NotLoggedIn("not_logged_in")
        return known(user)

    async def describe(self, user: KnownUser) -> Me:
        restaurant = await get_settings_of(self._database, user.restaurant_id)
        return Me(email=user.email, role=user.role, restaurant=restaurant.name)

    async def login(self, email: str, password: str, ip: str) -> tuple[KnownUser, str]:
        """Gives back the user and the secret token for their cookie.

        A wrong email, a wrong password and a switched-off user all get the same answer.
        """
        await self._count_password_try(email, ip)

        async with self._database.before_restaurant_is_known() as session:
            user = await repository.find_user_by_email(session, email)
        # Slow, so no database connection may wait for it.
        right = await self._passwords.match(password, user.password_hash if user else None)
        if user is None or not right:
            raise NotLoggedIn("wrong_login")

        token = new_token()
        async with self._database.for_restaurant(user.restaurant_id) as session:
            # The password could have changed since we read it. Then the old one opens nothing.
            if not await repository.still_has_password(session, user.id, user.password_hash):
                raise NotLoggedIn("wrong_login")
            await repository.delete_old_logins(session, user.id)
            await repository.add_login(session, user.id, hash_token(token), LOGIN_LASTS)
        return known(user), token

    async def logout(self, token: str | None) -> None:
        if token:
            async with self._database.before_restaurant_is_known() as session:
                await repository.delete_login(session, hash_token(token))

    async def change_password(
        self, user: KnownUser, token: str, old: str, new: str, ip: str
    ) -> None:
        """This login stays. All others end, because a thief could have one of them."""
        await self._count_password_try(user.email, ip)
        async with self._database.before_restaurant_is_known() as session:
            saved = await repository.find_user_by_email(session, user.email)
        if saved is None or not await self._passwords.match(old, saved.password_hash):
            raise BadInput("wrong_password")

        new_hash = await self._passwords.hash(new)
        async with self._database.for_restaurant(user.restaurant_id) as session:
            if not await repository.change_password(
                session, user.id, saved.password_hash, new_hash
            ):
                raise BadInput("wrong_password")
            await repository.delete_other_logins(session, user.id, keep=hash_token(token))

    async def _count_password_try(self, email: str, ip: str) -> None:
        """Counted before we look at the password, so 100 tries at once don't slip through."""
        # Redis is not the place for a real email address.
        person = hash_token(email).hex()
        await self._limiter.count("5/minute", "password", ip, person)
        # After the first one. If not, one person who keeps trying would lock out all colleagues,
        # because everybody in a restaurant has the same IP.
        await self._limiter.count("30/minute", "password", ip)
        await self._limiter.count("20/hour", "password", person)
