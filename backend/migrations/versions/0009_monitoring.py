"""When a feedback could start and when it was finished. The monitor needs both."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "feedback",
        sa.Column(
            "ready_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column("feedback", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True))
    # The monitor uses the same database user as the sweeper. It may see what the AI costs and
    # what time it is in a restaurant, but not its name or what customers said.
    op.execute(
        "GRANT SELECT (restaurant_id, provider, cost_inr, ok, created_at) ON ai_usage"
        " TO app_sweeper"
    )
    op.execute("GRANT SELECT (id, timezone) ON restaurants TO app_sweeper")


def downgrade() -> None:
    op.execute("REVOKE SELECT (id, timezone) ON restaurants FROM app_sweeper")
    op.execute(
        "REVOKE SELECT (restaurant_id, provider, cost_inr, ok, created_at) ON ai_usage"
        " FROM app_sweeper"
    )
    op.drop_column("feedback", "finished_at")
    op.drop_column("feedback", "ready_at")
