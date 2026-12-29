from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKeyConstraint, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.providers.interfaces import VECTOR_SIZE


class Embedding(Base):
    """The meaning of one point as numbers. One point can have one vector from each model.

    Vectors of two models can't be compared. So a new model first gets its own vectors next to
    the old ones, and then we switch.
    """

    __tablename__ = "embeddings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["observation_id", "restaurant_id"],
            ["observations.id", "observations.restaurant_id"],
            ondelete="CASCADE",
        ),
        Index("ix_embeddings_restaurant", "restaurant_id", "model"),
    )

    observation_id: Mapped[UUID] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[UUID]
    embedding: Mapped[list[float]] = mapped_column(Vector(VECTOR_SIZE))
