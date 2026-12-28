"""Pairing codes for tablets, and the rights to add and remove managers and tablets."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

MY_RESTAURANT = "restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"
MY_MANAGERS = f"{MY_RESTAURANT} AND role = 'manager'"


def upgrade() -> None:
    op.add_column("devices", sa.Column("pair_code_hash", sa.LargeBinary(), nullable=True))
    op.add_column(
        "devices", sa.Column("pair_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_unique_constraint(op.f("uq_devices_pair_code_hash"), "devices", ["pair_code_hash"])

    # Whatever goes wrong in the app, it can never make an owner or remove one.
    op.execute("GRANT INSERT (restaurant_id, email, password_hash, role) ON users TO app_user")
    op.execute("GRANT DELETE ON users TO app_user")
    op.execute(f"CREATE POLICY add_managers ON users FOR INSERT WITH CHECK ({MY_MANAGERS})")
    op.execute(f"CREATE POLICY remove_managers ON users FOR DELETE USING ({MY_MANAGERS})")

    # The same idea as for users: read before we know the restaurant, change only the own ones.
    op.execute(
        "GRANT INSERT (restaurant_id, name, pair_code_hash, pair_expires_at) ON devices TO app_user"
    )
    op.execute(
        "GRANT UPDATE (token_hash, pair_code_hash, pair_expires_at, is_active)"
        " ON devices TO app_user"
    )
    op.execute("ALTER TABLE devices ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY read_all ON devices FOR SELECT USING (true)")
    op.execute(f"CREATE POLICY add_own ON devices FOR INSERT WITH CHECK ({MY_RESTAURANT})")
    op.execute(
        f"CREATE POLICY change_own ON devices FOR UPDATE"
        f" USING ({MY_RESTAURANT}) WITH CHECK ({MY_RESTAURANT})"
    )


def downgrade() -> None:
    for policy in ("change_own", "add_own", "read_all"):
        op.execute(f"DROP POLICY {policy} ON devices")
    op.execute("ALTER TABLE devices DISABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE UPDATE (token_hash, pair_code_hash, pair_expires_at, is_active)"
        " ON devices FROM app_user"
    )
    op.execute(
        "REVOKE INSERT (restaurant_id, name, pair_code_hash, pair_expires_at)"
        " ON devices FROM app_user"
    )
    op.execute("DROP POLICY remove_managers ON users")
    op.execute("DROP POLICY add_managers ON users")
    op.execute("REVOKE DELETE ON users FROM app_user")
    op.execute("REVOKE INSERT (restaurant_id, email, password_hash, role) ON users FROM app_user")
    op.drop_constraint(op.f("uq_devices_pair_code_hash"), "devices")
    op.drop_column("devices", "pair_expires_at")
    op.drop_column("devices", "pair_code_hash")
