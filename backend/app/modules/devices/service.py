"""Which tablet is calling, and for which restaurant?"""

from dataclasses import dataclass
from uuid import UUID

from app.core.db import Database
from app.core.errors import NotPaired
from app.core.tokens import hash_token
from app.modules.devices import repository


@dataclass(frozen=True)
class KnownDevice:
    id: UUID
    restaurant_id: UUID


class DeviceService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def recognize(self, token: str | None) -> KnownDevice:
        """The only place where a tablet gets its restaurant. It never comes from the request."""
        if not token:
            raise NotPaired("not_paired")
        async with self._database.before_restaurant_is_known() as session:
            device = await repository.find_active_device(session, hash_token(token))
        if device is None:
            raise NotPaired("not_paired")
        return KnownDevice(device.id, device.restaurant_id)
