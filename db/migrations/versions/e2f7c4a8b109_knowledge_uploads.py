"""Retain original HR-uploaded knowledge files for source review."""

from alembic import op

revision = "e2f7c4a8b109"
down_revision = "c4e1a7d2b9f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS doc_chunks_vec_idx")
    op.execute("ALTER TABLE doc_chunks ALTER COLUMN embedding TYPE vector")
    op.execute("ALTER TABLE doc_chunks ADD COLUMN IF NOT EXISTS embedding_model text NOT NULL DEFAULT 'text-embedding-3-small'")
    op.execute("CREATE INDEX IF NOT EXISTS doc_chunks_model_idx ON doc_chunks (embedding_model)")
    op.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_organization text NOT NULL DEFAULT 'BX'")
    op.execute("CREATE INDEX IF NOT EXISTS documents_organization_idx ON documents (source_organization, status, effective_from)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS knowledge_uploads (
            document_id uuid PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
            filename text NOT NULL,
            content_type text NOT NULL,
            sha256 text NOT NULL,
            body bytea NOT NULL
        )
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS doc_chunks_model_idx")
    op.execute("ALTER TABLE doc_chunks DROP COLUMN IF EXISTS embedding_model")
    op.execute("DROP TABLE IF EXISTS knowledge_uploads")
    op.execute("DROP INDEX IF EXISTS documents_organization_idx")
    op.execute("ALTER TABLE documents DROP COLUMN IF EXISTS source_organization")
