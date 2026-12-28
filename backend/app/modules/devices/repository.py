from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.devices.models import Device


async def find_active_device(session: AsyncSession, token_hash: bytes) -> Device | None:
    return await session.scalar(
        select(Device).where(Device.token_hash == token_hash, Device.is_active)
    )


async def list_active(session: AsyncSession, restaurant_id: UUID) -> Sequence[Device]:
    found = await session.scalars(
        select(Device)
        .where(Device.restaurant_id == restaurant_id, Device.is_active)
        .order_by(Device.created_at)
    )
    return found.all()


async def add(
    session: AsyncSession, restaurant_id: UUID, name: str, code_hash: bytes, works_for: timedelta
) -> UUID:
    added = await session.execute(
        insert(Device)
        .values(
            restaurant_id=restaurant_id,
            name=name,
            pair_code_hash=code_hash,
            pair_expires_at=func.now() + works_for,
        )
        .returning(Device.id)
    )
    return added.scalar_one()


async def find_by_code(session: AsyncSession, code_hash: bytes) -> Device | None:
    return await session.scalar(
        select(Device).where(
            Device.pair_code_hash == code_hash,
            Device.pair_expires_at > func.now(),
            Device.is_active,
        )
    )


async def use_code(
    session: AsyncSession, device_id: UUID, code_hash: bytes, token_hash: bytes
) -> bool:
    """Code out and token in, in one step. False means that someone else used the code first."""
    paired = await session.scalar(
        update(Device)
        .where(Device.id == device_id, Device.pair_code_hash == code_hash, Device.is_active)
        .values(token_hash=token_hash, pair_code_hash=None, pair_expires_at=None)
        .returning(Device.id)
    )
    return paired is not None


async def switch_off(session: AsyncSession, restaurant_id: UUID, device_id: UUID) -> bool:
    removed = await session.scalar(
        update(Device)
        .where(Device.id == device_id, Device.restaurant_id == restaurant_id, Device.is_active)
        .values(is_active=False, token_hash=None, pair_code_hash=None, pair_expires_at=None)
        .returning(Device.id)
    )
    return removed is not None
