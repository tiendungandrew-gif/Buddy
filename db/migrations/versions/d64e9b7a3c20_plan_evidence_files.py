"""Keep uploaded checklist evidence private and scoped to its plan item."""

from alembic import op

revision = "d64e9b7a3c20"
down_revision = "c52d8a6e4f19"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS plan_evidence_files (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            item_id uuid NOT NULL REFERENCES plan_items(id) ON DELETE CASCADE,
            filename text NOT NULL,
            content_type text NOT NULL,
            body bytea NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS plan_evidence_files_item_idx ON plan_evidence_files(item_id)")


def downgrade():
    op.execute("DROP TABLE IF EXISTS plan_evidence_files")
