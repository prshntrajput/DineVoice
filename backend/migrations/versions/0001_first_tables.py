"""First tables, with a wall between restaurants (Row Level Security)."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Every table that holds data of customers or costs of one restaurant.
PROTECTED_TABLES = ("feedback", "transcripts", "observations", "ai_usage")


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), server_default="Asia/Kolkata", nullable=False),
        sa.Column(
            "stt_keyterms", sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cardinality(stt_keyterms) <= 50", name=op.f("ck_restaurants_stt_keyterms")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
    )
    op.create_table(
        "ai_usage",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("feedback_id", sa.Uuid(), nullable=True),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("audio_seconds", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("cost_inr", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_ai_usage_restaurant_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_usage")),
    )
    op.create_index("ix_ai_usage_list", "ai_usage", ["restaurant_id", "created_at"], unique=False)
    op.create_table(
        "devices",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_devices_restaurant_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_devices_id_restaurant_id")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_devices_token_hash")),
    )
    op.create_table(
        "feedback",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("client_submission_id", sa.Uuid(), nullable=False),
        sa.Column("audio_key", sa.Text(), nullable=True),
        sa.Column("audio_seconds", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("consent_version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("lock_token", sa.Uuid(), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now() + interval '1 minute'"),
            nullable=False,
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'done', 'needs_review', 'failed')",
            name=op.f("ck_feedback_status"),
        ),
        sa.ForeignKeyConstraint(
            ["device_id", "restaurant_id"],
            ["devices.id", "devices.restaurant_id"],
            name=op.f("fk_feedback_device_id_restaurant_id"),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_feedback_restaurant_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_feedback")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_feedback_id_restaurant_id")),
        sa.UniqueConstraint(
            "restaurant_id",
            "client_submission_id",
            name=op.f("uq_feedback_restaurant_id_client_submission_id"),
        ),
    )
    op.create_index(
        "ix_feedback_due",
        "feedback",
        ["next_attempt_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('queued', 'processing')"),
    )
    op.create_index(
        "ix_feedback_list",
        "feedback",
        ["restaurant_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "observations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("feedback_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("aspect", sa.Text(), nullable=False),
        sa.Column("sentiment", sa.Text(), nullable=False),
        sa.Column("observation", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), server_default="ai", nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('food_quality', 'drink_quality', 'ingredient_quality', 'consistency', "
            "'service', 'waiting_time', 'cleanliness', 'ambience', 'price', 'order_accuracy', "
            "'other')",
            name=op.f("ck_observations_category"),
        ),
        sa.CheckConstraint(
            "sentiment IN ('positive', 'negative', 'neutral')",
            name=op.f("ck_observations_sentiment"),
        ),
        sa.CheckConstraint("source IN ('ai', 'human')", name=op.f("ck_observations_source")),
        sa.ForeignKeyConstraint(
            ["feedback_id", "restaurant_id"],
            ["feedback.id", "feedback.restaurant_id"],
            name=op.f("fk_observations_feedback_id_restaurant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_observations")),
    )
    op.create_index("ix_observations_feedback", "observations", ["feedback_id"], unique=False)
    op.create_index(
        "ix_observations_filter",
        "observations",
        ["restaurant_id", sa.literal_column("feedback_at DESC"), "category", "sentiment"],
        unique=False,
    )
    op.create_table(
        "transcripts",
        sa.Column("feedback_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("language_code", sa.Text(), nullable=True),
        sa.Column("language_probability", sa.Double(), nullable=True),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["feedback_id", "restaurant_id"],
            ["feedback.id", "feedback.restaurant_id"],
            name=op.f("fk_transcripts_feedback_id_restaurant_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("feedback_id", name=op.f("pk_transcripts")),
    )
    hide_other_restaurants()
    give_rights()


def hide_other_restaurants() -> None:
    """Without app.restaurant_id a query finds zero rows. So a forgotten filter leaks nothing."""
    same_restaurant = "restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"
    for table in PROTECTED_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_only ON {table} "
            f"USING ({same_restaurant}) WITH CHECK ({same_restaurant})"
        )


def give_rights() -> None:
    """Each user gets only what it needs. infra/postgres/roles.sql creates the users."""
    op.execute("GRANT SELECT ON restaurants, devices TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON feedback TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON transcripts, observations TO app_user")
    op.execute("GRANT SELECT, INSERT ON ai_usage TO app_user")
    op.execute("GRANT SELECT, UPDATE ON feedback TO app_sweeper")


def downgrade() -> None:
    op.drop_table("transcripts")
    op.drop_index("ix_observations_filter", table_name="observations")
    op.drop_index("ix_observations_feedback", table_name="observations")
    op.drop_table("observations")
    op.drop_index("ix_feedback_list", table_name="feedback")
    op.drop_index(
        "ix_feedback_due",
        table_name="feedback",
        postgresql_where=sa.text("status IN ('queued', 'processing')"),
    )
    op.drop_table("feedback")
    op.drop_table("devices")
    op.drop_index("ix_ai_usage_list", table_name="ai_usage")
    op.drop_table("ai_usage")
    op.drop_table("restaurants")
