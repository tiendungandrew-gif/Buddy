"""Add separately scoped CMND/CCCD fields to credential profiles.

Revision ID: b41d9f2a7c63
Revises: 91c2f083ab14
"""

from alembic import op

revision = "b41d9f2a7c63"
down_revision = "91c2f083ab14"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE credential_profiles ADD COLUMN IF NOT EXISTS identity_document_type text")
    op.execute("ALTER TABLE credential_profiles ADD COLUMN IF NOT EXISTS identity_document_number text")
    op.execute("ALTER TABLE credential_profiles ADD COLUMN IF NOT EXISTS identity_document_issued_on date")
    op.execute("ALTER TABLE credential_profiles ADD COLUMN IF NOT EXISTS identity_document_issuer text")
    op.execute("ALTER TABLE credential_profiles ADD CONSTRAINT credential_identity_type "
               "CHECK (identity_document_type IN ('CMND','CCCD'))")
    op.execute("ALTER TABLE credential_profiles ADD CONSTRAINT credential_identity_number "
               "CHECK (identity_document_number ~ '^[0-9]{9,12}$')")


def downgrade():
    op.execute("ALTER TABLE credential_profiles DROP CONSTRAINT credential_identity_number")
    op.execute("ALTER TABLE credential_profiles DROP CONSTRAINT credential_identity_type")
    op.execute("ALTER TABLE credential_profiles DROP COLUMN identity_document_issuer")
    op.execute("ALTER TABLE credential_profiles DROP COLUMN identity_document_issued_on")
    op.execute("ALTER TABLE credential_profiles DROP COLUMN identity_document_number")
    op.execute("ALTER TABLE credential_profiles DROP COLUMN identity_document_type")
