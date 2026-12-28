from datetime import datetime
from uuid import UUID

from sqlalchemy import ARRAY, CheckConstraint, DateTime, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Restaurant(Base):
    __tablename__ = "restaurants"
    # Sarvam accepts at most 50 words.
    __table_args__ = (CheckConstraint("cardinality(stt_keyterms) <= 50", name="stt_keyterms"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    name: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, server_default="Asia/Kolkata")
    # Dish names that help the speech model.
    stt_keyterms: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
