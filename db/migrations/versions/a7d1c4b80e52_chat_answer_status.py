"""Keep the agent's verdict with each chat message so reloading history keeps it."""

from alembic import op

revision = "a7d1c4b80e52"
down_revision = "c842f1e90a31"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS status text")
    op.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS warning text")
    op.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS contact_hr boolean NOT NULL DEFAULT false")


def downgrade():
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS contact_hr")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS warning")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS status")
