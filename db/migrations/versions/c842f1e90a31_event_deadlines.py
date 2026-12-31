"""Keep source deadlines that depend on an event instead of a start-date offset."""

from alembic import op

revision = "c842f1e90a31"
down_revision = "f71c2e8b9a40"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE requirement_items ALTER COLUMN offset_days DROP NOT NULL")
    op.execute("ALTER TABLE requirement_items ALTER COLUMN offset_days DROP DEFAULT")
    op.execute("ALTER TABLE requirement_items ADD COLUMN IF NOT EXISTS deadline_event text")
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conrelid = 'requirement_items'::regclass AND conname = 'requirement_deadline'
        ) THEN
            ALTER TABLE requirement_items ADD CONSTRAINT requirement_deadline
                CHECK ((offset_days IS NULL) <> (deadline_event IS NULL));
        END IF;
    END $$""")


def downgrade():
    op.execute("ALTER TABLE requirement_items DROP CONSTRAINT IF EXISTS requirement_deadline")
    op.execute("ALTER TABLE requirement_items DROP COLUMN IF EXISTS deadline_event")
    op.execute("UPDATE requirement_items SET offset_days = 0 WHERE offset_days IS NULL")
    op.execute("ALTER TABLE requirement_items ALTER COLUMN offset_days SET DEFAULT 0")
    op.execute("ALTER TABLE requirement_items ALTER COLUMN offset_days SET NOT NULL")
