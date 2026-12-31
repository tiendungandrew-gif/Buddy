"""Keep one reminder per plan item and attempt."""

from alembic import op

revision = "ab60e12c9f01"
down_revision = "f86a2d0b7c44"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE UNIQUE INDEX plan_reminders_attempt_idx
        ON reminders (plan_item_id, attempt) WHERE plan_item_id IS NOT NULL
    """)


def downgrade():
    op.execute("DROP INDEX plan_reminders_attempt_idx")
