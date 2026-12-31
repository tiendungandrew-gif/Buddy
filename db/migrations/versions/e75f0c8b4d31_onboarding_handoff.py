"""Link access approvals to checklist items and reopen completed onboarding when work changes."""

from alembic import op

revision = "e75f0c8b4d31"
down_revision = "d64e9b7a3c20"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE approvals ADD COLUMN IF NOT EXISTS plan_item_id uuid REFERENCES plan_items(id)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS approvals_pending_item_idx ON approvals(plan_item_id) WHERE status='pending'")
    op.execute("""
        CREATE OR REPLACE FUNCTION reopen_onboarding() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.status NOT IN ('done','skipped') THEN
                UPDATE employees SET status='active'
                WHERE status='completed' AND id=(
                    SELECT employee_id FROM onboarding_plans WHERE id=NEW.plan_id AND status='active'
                );
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER reopen_onboarding_on_item_change AFTER INSERT OR UPDATE OF status ON plan_items
        FOR EACH ROW EXECUTE FUNCTION reopen_onboarding();
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS reopen_onboarding_on_item_change ON plan_items")
    op.execute("DROP FUNCTION IF EXISTS reopen_onboarding()")
    op.execute("DROP INDEX IF EXISTS approvals_pending_item_idx")
    op.execute("ALTER TABLE approvals DROP COLUMN IF EXISTS plan_item_id")
