"""One recording and everything the AI made from it.

Foreign keys use two columns, (id, restaurant_id). So the database itself refuses a row that
points to another restaurant's row.
"""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, only_values
from app.modules.extraction.schemas import Category, Sentiment

Status = Literal["queued", "processing", "done", "needs_review", "failed"]
Source = Literal["ai", "human"]


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        only_values("status", Status),
        # The same recording sent twice stays one row.
        UniqueConstraint("restaurant_id", "client_submission_id"),
        UniqueConstraint("id", "restaurant_id"),
        ForeignKeyConstraint(
            ["device_id", "restaurant_id"], ["devices.id", "devices.restaurant_id"]
        ),
        Index("ix_feedback_list", "restaurant_id", text("created_at DESC")),
        # Small index: only the rows that still have work to do.
        Index(
            "ix_feedback_due",
            "next_attempt_at",
            postgresql_where=text("status IN ('queued', 'processing')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    device_id: Mapped[UUID]
    client_submission_id: Mapped[UUID]
    audio_key: Mapped[str | None] = mapped_column(Text)
    audio_seconds: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    consent_version: Mapped[str] = mapped_column(Text)

    status: Mapped[str] = mapped_column(Text, server_default="queued")
    error_code: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    # The worker that holds this token owns the job, until locked_until.
    lock_token: Mapped[UUID | None]
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # One minute later, so the normal job gets its chance before the sweeper.
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now() + interval '1 minute'")
    )

    # Since when a worker could read it. While it waits for a service that is down, this is the
    # time of the next attempt. So finished_at - ready_at is only the time that we needed.
    ready_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TranscriptRow(Base):
    """The text from the speech model. Saved at once, so we never pay for it twice."""

    __tablename__ = "transcripts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["feedback_id", "restaurant_id"],
            ["feedback.id", "feedback.restaurant_id"],
            ondelete="CASCADE",
        ),
    )

    feedback_id: Mapped[UUID] = mapped_column(primary_key=True)
    restaurant_id: Mapped[UUID]
    text: Mapped[str] = mapped_column(Text)
    language_code: Mapped[str | None] = mapped_column(Text)
    language_probability: Mapped[float | None]
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ObservationRow(Base):
    """One separate point from the customer, with the words that prove it."""

    __tablename__ = "observations"
    __table_args__ = (
        only_values("category", Category),
        only_values("sentiment", Sentiment),
        only_values("source", Source),
        ForeignKeyConstraint(
            ["feedback_id", "restaurant_id"],
            ["feedback.id", "feedback.restaurant_id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_observations_filter",
            "restaurant_id",
            text("feedback_at DESC"),
            "category",
            "sentiment",
        ),
        Index("ix_observations_feedback", "feedback_id"),
        Index("ix_observations_search", "search_text", postgresql_using="gin"),
        UniqueConstraint("id", "restaurant_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    restaurant_id: Mapped[UUID]
    feedback_id: Mapped[UUID]
    category: Mapped[str] = mapped_column(Text)
    aspect: Mapped[str] = mapped_column(Text)
    sentiment: Mapped[str] = mapped_column(Text)
    observation: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, server_default="ai")
    prompt_version: Mapped[str | None] = mapped_column(Text)
    # Copied from the feedback, so date filters need no join.
    feedback_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The words in their basic form: "waited" and "waiting" are both "wait". Postgres fills it.
    search_text: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english'::regconfig, (aspect || ' '::text) || observation)",
            persisted=True,
        ),
        deferred=True,
    )
