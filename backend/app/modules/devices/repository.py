from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.devices.models import Device


async def find_active_device(session: AsyncSession, token_hash: bytes) -> Device | None:
    return await session.scalar(
        select(Device).where(Device.token_hash == token_hash, Device.is_active)
    )
