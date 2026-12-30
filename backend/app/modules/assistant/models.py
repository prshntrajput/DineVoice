from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, ForeignKey, Index, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, only_values
from app.modules.assistant.schemas import Outcome


class AssistantLog(Base):
    """One question of an owner. It has the IDs of the feedback behind the answer, and not what
    the customers said. So when a feedback is deleted, its words are really gone."""

    __tablename__ = "assistant_logs"
    __table_args__ = (
        only_values("outcome", Outcome),
        Index("ix_assistant_logs_conversation", "restaurant_id", "conversation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    # A removed manager is really deleted. The question stays, without a name.
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    conversation_id: Mapped[UUID]
    question: Mapped[str] = mapped_column(Text)
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    outcome: Mapped[str] = mapped_column(Text)
    feedback_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
