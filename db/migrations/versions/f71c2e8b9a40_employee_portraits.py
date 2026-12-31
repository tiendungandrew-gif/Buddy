"""Store employee portraits through intake and onboarding."""

from alembic import op

revision = "f71c2e8b9a40"
down_revision = "ab60e12c9f01"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE employees ADD COLUMN IF NOT EXISTS photo bytea")
    op.execute("ALTER TABLE intake_items ADD COLUMN IF NOT EXISTS photo bytea")
    op.execute("ALTER TABLE intake_items ADD COLUMN IF NOT EXISTS photo_source text")
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'intake_items_photo_source_check') THEN
            ALTER TABLE intake_items ADD CONSTRAINT intake_items_photo_source_check
                CHECK (photo_source = 'cv');
        END IF;
    END $$""")
    op.execute("ALTER TABLE intake_items DROP CONSTRAINT IF EXISTS intake_items_flags_check")
    op.execute("""ALTER TABLE intake_items ADD CONSTRAINT intake_items_flags_check CHECK (
        flags <@ ARRAY['missing_decision','duplicate','possible_rehire','instruction_like_content',
                       'roster_cv_mismatch','unknown_manager','fallback_requirement_set','no_cv',
                       'has_photo','no_photo','unreadable','not_personalized','item_rejected',
                       'requirement_backfilled'])""")


def downgrade():
    op.execute("UPDATE intake_items SET flags = array_remove(array_remove(flags, 'has_photo'), 'no_photo')")
    op.execute("ALTER TABLE intake_items DROP CONSTRAINT IF EXISTS intake_items_flags_check")
    op.execute("""ALTER TABLE intake_items ADD CONSTRAINT intake_items_flags_check CHECK (
        flags <@ ARRAY['missing_decision','duplicate','possible_rehire','instruction_like_content',
                       'roster_cv_mismatch','unknown_manager','fallback_requirement_set','no_cv',
                       'unreadable','not_personalized','item_rejected','requirement_backfilled'])""")
    op.execute("ALTER TABLE intake_items DROP COLUMN IF EXISTS photo_source")
    op.execute("ALTER TABLE intake_items DROP COLUMN IF EXISTS photo")
    op.execute("ALTER TABLE employees DROP COLUMN IF EXISTS photo")
