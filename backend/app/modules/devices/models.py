from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, LargeBinary, Text, UniqueConstraint, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Device(Base):
    """A tablet that may send feedback for one restaurant."""

    __tablename__ = "devices"
    # Looks useless next to the primary key, but feedback needs it to point to both columns.
    __table_args__ = (UniqueConstraint("id", "restaurant_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(Text)
    # Only the hash. Someone who steals the database can't pretend to be a tablet.
    token_hash: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    # Only while the tablet waits for its code. Using the code empties both.
    pair_code_hash: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    pair_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
