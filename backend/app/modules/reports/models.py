from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, only_values

# waiting: the AI writes later | too_few: too little feedback for a text | failed: the AI's text
# did not fit the facts, so nobody sees it.
WordsStatus = Literal["waiting", "done", "too_few", "failed"]


class Report(Base):
    """One week of one restaurant. The facts come first and never change, the words come later."""

    __tablename__ = "reports"
    __table_args__ = (
        only_values("words_status", WordsStatus),
        # Two jobs at the same moment still make only one report.
        UniqueConstraint("restaurant_id", "period_start", "period_end"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    period_start: Mapped[date]
    period_end: Mapped[date]
    # Numbers and feedback IDs from SQL. No customer words, so a deleted feedback is really gone.
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)
    words: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    words_status: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
