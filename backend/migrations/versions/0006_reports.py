"""Weekly reports."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

MY_RESTAURANT = "restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("facts", postgresql.JSONB(), nullable=False),
        sa.Column("words", postgresql.JSONB(), nullable=True),
        sa.Column("words_status", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "words_status IN ('waiting', 'done', 'too_few', 'failed')",
            name=op.f("ck_reports_words_status"),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_reports_restaurant_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
        sa.UniqueConstraint(
            "restaurant_id",
            "period_start",
            "period_end",
            name=op.f("uq_reports_restaurant_id_period_start_period_end"),
        ),
    )
    op.execute("ALTER TABLE reports ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_only ON reports USING ({MY_RESTAURANT}) WITH CHECK ({MY_RESTAURANT})"
    )
    # The app can add the words later. The facts of a saved report can't be changed.
    op.execute("GRANT SELECT, INSERT ON reports TO app_user")
    op.execute("GRANT UPDATE (words, words_status, prompt_version, model) ON reports TO app_user")


def downgrade() -> None:
    op.drop_table("reports")
