"""Questions that owners asked the assistant."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

MY_RESTAURANT = "restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "assistant_logs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("plan", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("feedback_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('answered', 'only_sources', 'no_feedback', 'not_about_feedback',"
            " 'not_understood')",
            name=op.f("ck_assistant_logs_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_assistant_logs_restaurant_id")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_assistant_logs_user_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_logs")),
    )
    op.create_index(
        "ix_assistant_logs_conversation",
        "assistant_logs",
        ["restaurant_id", "conversation_id", "created_at"],
    )
    op.execute("ALTER TABLE assistant_logs ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_only ON assistant_logs"
        f" USING ({MY_RESTAURANT}) WITH CHECK ({MY_RESTAURANT})"
    )
    op.execute("GRANT SELECT, INSERT ON assistant_logs TO app_user")


def downgrade() -> None:
    op.drop_table("assistant_logs")
