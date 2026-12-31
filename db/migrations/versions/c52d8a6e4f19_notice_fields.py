"""Store published notice titles and priorities."""

from alembic import op

revision = "c52d8a6e4f19"
down_revision = "b41d9f2a7c63"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE notices ADD COLUMN IF NOT EXISTS title text NOT NULL DEFAULT 'Thông báo'")
    op.execute("ALTER TABLE notices ADD COLUMN IF NOT EXISTS priority text NOT NULL DEFAULT 'normal'")
    op.execute("ALTER TABLE notices DROP CONSTRAINT IF EXISTS notices_priority_check")
    op.execute("ALTER TABLE notices ADD CONSTRAINT notices_priority_check CHECK (priority IN ('normal','attention','urgent'))")


def downgrade():
    op.execute("ALTER TABLE notices DROP CONSTRAINT IF EXISTS notices_priority_check")
    op.execute("ALTER TABLE notices DROP COLUMN IF EXISTS priority")
    op.execute("ALTER TABLE notices DROP COLUMN IF EXISTS title")
