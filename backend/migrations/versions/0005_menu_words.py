"""The app may change the menu words of a restaurant, and nothing else of it."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

MYSELF = "id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("GRANT UPDATE (stt_keyterms) ON restaurants TO app_user")
    op.execute("ALTER TABLE restaurants ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY read_all ON restaurants FOR SELECT USING (true)")
    op.execute(
        f"CREATE POLICY change_own ON restaurants FOR UPDATE USING ({MYSELF}) WITH CHECK ({MYSELF})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY change_own ON restaurants")
    op.execute("DROP POLICY read_all ON restaurants")
    op.execute("ALTER TABLE restaurants DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE UPDATE (stt_keyterms) ON restaurants FROM app_user")
