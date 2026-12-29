"""Search by meaning (vectors) and by words (tsvector)."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

MY_RESTAURANT = "restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"
SEARCH_TEXT = "to_tsvector('english'::regconfig, (aspect || ' '::text) || observation)"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Postgres fills this column by itself, so it can never be old.
    op.add_column(
        "observations",
        sa.Column("search_text", postgresql.TSVECTOR(), sa.Computed(SEARCH_TEXT, persisted=True)),
    )
    op.create_index(
        "ix_observations_search", "observations", ["search_text"], postgresql_using="gin"
    )
    op.create_unique_constraint(
        op.f("uq_observations_id_restaurant_id"), "observations", ["id", "restaurant_id"]
    )
    op.create_table(
        "embeddings",
        sa.Column("observation_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.ForeignKeyConstraint(
            ["observation_id", "restaurant_id"],
            ["observations.id", "observations.restaurant_id"],
            name=op.f("fk_embeddings_observation_id_restaurant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("observation_id", "model", name=op.f("pk_embeddings")),
    )
    op.create_index("ix_embeddings_restaurant", "embeddings", ["restaurant_id", "model"])
    op.execute("ALTER TABLE embeddings ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_only ON embeddings"
        f" USING ({MY_RESTAURANT}) WITH CHECK ({MY_RESTAURANT})"
    )
    # No UPDATE: a point never changes, so its vector never does. A new point gets a new one.
    op.execute("GRANT SELECT, INSERT ON embeddings TO app_user")


def downgrade() -> None:
    op.drop_table("embeddings")
    op.drop_constraint(op.f("uq_observations_id_restaurant_id"), "observations")
    op.drop_index("ix_observations_search", table_name="observations")
    op.drop_column("observations", "search_text")
    op.execute("DROP EXTENSION vector")
