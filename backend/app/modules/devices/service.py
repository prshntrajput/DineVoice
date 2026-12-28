"""Which tablet is calling, and for which restaurant?"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.core.db import Database
from app.core.errors import BadInput, NotFound, NotPaired
from app.core.rate_limit import RateLimiter
from app.core.tokens import hash_token, new_token
from app.modules.devices import repository
from app.modules.devices.models import Device
from app.modules.devices.schemas import PairCode, Tablet, TabletStatus, ThisTablet
from app.modules.restaurants.service import get_settings_of

# Without 0, O, 1, I and L. People read this code from one screen and type it on another.
CODE_LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 8
CODE_WORKS_FOR = timedelta(minutes=10)
# Browsers keep a cookie for at most 400 days. Each start of the recording screen renews it.
PAIRING_LASTS = timedelta(days=400)


@dataclass(frozen=True)
class KnownDevice:
    id: UUID
    restaurant_id: UUID
    name: str


class DeviceService:
    def __init__(self, database: Database, limiter: RateLimiter) -> None:
        self._database = database
        self._limiter = limiter

    async def recognize(self, token: str | None) -> KnownDevice:
        """The only place where a tablet gets its restaurant. It never comes from the request."""
        if not token:
            raise NotPaired("not_paired")
        async with self._database.before_restaurant_is_known() as session:
            device = await repository.find_active_device(session, hash_token(token))
        if device is None:
            raise NotPaired("not_paired")
        return KnownDevice(device.id, device.restaurant_id, device.name)

    async def describe(self, device: KnownDevice) -> ThisTablet:
        restaurant = await get_settings_of(self._database, device.restaurant_id)
        return ThisTablet(
            name=device.name, restaurant=restaurant.name, restaurant_id=device.restaurant_id
        )

    async def list(self, restaurant_id: UUID) -> list[Tablet]:
        async with self._database.for_restaurant(restaurant_id) as session:
            devices = await repository.list_active(session, restaurant_id)
        return [Tablet(id=device.id, name=device.name, status=status(device)) for device in devices]

    async def add(self, restaurant_id: UUID, name: str) -> PairCode:
        """Makes a tablet that waits for its code. We save only the hash of the code."""
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
        async with self._database.for_restaurant(restaurant_id) as session:
            device_id = await repository.add(
                session, restaurant_id, name, hash_token(code), CODE_WORKS_FOR
            )
        minutes = int(CODE_WORKS_FOR.total_seconds() // 60)
        return PairCode(id=device_id, code=f"{code[:4]}-{code[4:]}", works_for_minutes=minutes)

    async def pair(self, typed_code: str, ip: str) -> tuple[KnownDevice, str]:
        """Gives back the tablet and the secret token for its cookie. A code works one time."""
        await self._limiter.count("5/minute", "pair", ip)
        code_hash = hash_token(typed_code.upper().replace("-", "").replace(" ", ""))
        async with self._database.before_restaurant_is_known() as session:
            device = await repository.find_by_code(session, code_hash)
        if device is None:
            raise BadInput("wrong_code")

        token = new_token()
        async with self._database.for_restaurant(device.restaurant_id) as session:
            # Two tablets can type the same code at the same moment. Only one of them gets in.
            if not await repository.use_code(session, device.id, code_hash, hash_token(token)):
                raise BadInput("wrong_code")
        return KnownDevice(device.id, device.restaurant_id, device.name), token

    async def remove(self, restaurant_id: UUID, device_id: UUID) -> None:
        """Its feedback stays. The next upload from this tablet is refused."""
        async with self._database.for_restaurant(restaurant_id) as session:
            if not await repository.switch_off(session, restaurant_id, device_id):
                raise NotFound("tablet_not_found")


def status(device: Device) -> TabletStatus:
    if device.token_hash is not None:
        return "paired"
    if device.pair_expires_at is not None and device.pair_expires_at > datetime.now(UTC):
        return "waiting"
    return "code_expired"
