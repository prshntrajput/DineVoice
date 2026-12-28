"""The owner decides who else can see the dashboard."""

from uuid import UUID

from app.core.db import Database
from app.core.errors import Conflict, NotFound
from app.modules.auth import repository
from app.modules.auth.passwords import Passwords
from app.modules.auth.schemas import Manager


class ManagerService:
    def __init__(self, database: Database, passwords: Passwords) -> None:
        self._database = database
        self._passwords = passwords

    async def list(self, restaurant_id: UUID) -> list[Manager]:
        async with self._database.for_restaurant(restaurant_id) as session:
            managers = await repository.list_managers(session, restaurant_id)
        return [Manager(id=manager.id, email=manager.email) for manager in managers]

    async def add(self, restaurant_id: UUID, email: str, password: str) -> Manager:
        """The owner chooses the first password. The manager can change it after the login."""
        password_hash = await self._passwords.hash(password)
        async with self._database.for_restaurant(restaurant_id) as session:
            user_id = await repository.add_manager(session, restaurant_id, email, password_hash)
        if user_id is None:
            raise Conflict("email_taken")
        return Manager(id=user_id, email=email)

    async def remove(self, restaurant_id: UUID, user_id: UUID) -> None:
        """All logins of this person end at once, because Postgres deletes them too."""
        async with self._database.for_restaurant(restaurant_id) as session:
            if not await repository.delete_manager(session, restaurant_id, user_id):
                raise NotFound("manager_not_found")
