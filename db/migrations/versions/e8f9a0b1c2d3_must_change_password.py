"""Add must_change_password flag to users table for mandatory first-login password change."""

from alembic import op

revision = "e8f9a0b1c2d3"
down_revision = "c842f1e90a31"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password boolean NOT NULL DEFAULT false")


def downgrade():
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS must_change_password")
