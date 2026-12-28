from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, LargeBinary, Text, func, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, only_values

Role = Literal["owner", "manager"]


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        only_values("role", Role),
        # "Asha@x.com" and "asha@x.com" are the same person.
        Index("ix_users_email", text("lower(email)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginSession(Base):
    """One login. Deleting the row logs the person out at once."""

    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
