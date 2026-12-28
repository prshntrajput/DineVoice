from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as insert_or_skip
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


async def find_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(func.lower(User.email) == email, User.is_active))


async def still_has_password(session: AsyncSession, user_id: UUID, password_hash: str) -> bool:
    """The lock (FOR SHARE) holds until we are done, so the password can't change meanwhile."""
    found = await session.scalar(
        select(User.id)
        .where(User.id == user_id, User.password_hash == password_hash, User.is_active)
        .with_for_update(read=True)
    )
    return found is not None


async def add_login(
    session: AsyncSession, user_id: UUID, token_hash: bytes, lasts: timedelta
) -> None:
    await session.execute(
        insert(LoginSession).values(
            token_hash=token_hash, user_id=user_id, expires_at=func.now() + lasts
        )
    )


async def delete_old_logins(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user_id, LoginSession.expires_at <= func.now()
        )
    )


async def delete_login(session: AsyncSession, token_hash: bytes) -> None:
    await session.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash))


async def delete_other_logins(session: AsyncSession, user_id: UUID, keep: bytes) -> None:
    await session.execute(
        delete(LoginSession).where(LoginSession.user_id == user_id, LoginSession.token_hash != keep)
    )


async def change_password(
    session: AsyncSession, user_id: UUID, old_hash: str, new_hash: str
) -> bool:
    """False means that the password was changed by someone else in the same moment."""
    changed = await session.scalar(
        update(User)
        .where(User.id == user_id, User.password_hash == old_hash)
        .values(password_hash=new_hash)
        .returning(User.id)
    )
    return changed is not None


async def list_managers(session: AsyncSession, restaurant_id: UUID) -> Sequence[User]:
    found = await session.scalars(
        select(User)
        .where(User.restaurant_id == restaurant_id, User.role == "manager")
        .order_by(User.email)
    )
    return found.all()


async def add_manager(
    session: AsyncSession, restaurant_id: UUID, email: str, password_hash: str
) -> UUID | None:
    """None means that this email is already used, maybe in another restaurant."""
    return await session.scalar(
        insert_or_skip(User)
        .values(
            restaurant_id=restaurant_id, email=email, password_hash=password_hash, role="manager"
        )
        .on_conflict_do_nothing()
        .returning(User.id)
    )


async def delete_manager(session: AsyncSession, restaurant_id: UUID, user_id: UUID) -> bool:
    deleted = await session.scalar(
        delete(User)
        .where(User.id == user_id, User.restaurant_id == restaurant_id, User.role == "manager")
        .returning(User.id)
    )
    return deleted is not None
