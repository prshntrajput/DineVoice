from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import LoginSession, User


async def find_logged_in_user(session: AsyncSession, token_hash: bytes) -> User | None:
    return await session.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(
            LoginSession.token_hash == token_hash,
            LoginSession.expires_at > func.now(),
            User.is_active,
        )
    )
