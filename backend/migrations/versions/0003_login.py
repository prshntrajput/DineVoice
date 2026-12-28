"""The app may log people in and out, and change their password."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

MY_RESTAURANT = "restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("GRANT INSERT, DELETE ON sessions TO app_user")
    # Only this column. So no mistake in the app can turn a manager into an owner.
    op.execute("GRANT UPDATE (password_hash) ON users TO app_user")

    # Reading must work before we know the restaurant. Changing works only inside the own one.
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY read_all ON users FOR SELECT USING (true)")
    op.execute(
        f"CREATE POLICY change_own ON users FOR UPDATE"
        f" USING ({MY_RESTAURANT}) WITH CHECK ({MY_RESTAURANT})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY change_own ON users")
    op.execute("DROP POLICY read_all ON users")
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE UPDATE (password_hash) ON users FROM app_user")
    op.execute("REVOKE INSERT, DELETE ON sessions FROM app_user")
