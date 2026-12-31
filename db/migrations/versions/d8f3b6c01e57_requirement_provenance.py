"""xuat xu cua yeu cau bat buoc: source_document_id, source_quote

Revision ID: d8f3b6c01e57
Revises: c4e1a7d2b9f3
Create Date: 2026-10-01 00:00:00

Migration 1 đọc db/schema.sql lúc chạy, nên DB tạo mới đã có sẵn hai cột này; mọi bước
idempotent (IF NOT EXISTS) để DB mới và DB cũ cùng về một schema. Nguồn DDL: ARCHITECTURE.md §4.3.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d8f3b6c01e57"
down_revision: str | Sequence[str] | None = "c4e1a7d2b9f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = """
ALTER TABLE requirement_items ADD COLUMN IF NOT EXISTS source_document_id text;
ALTER TABLE requirement_items ADD COLUMN IF NOT EXISTS source_quote       text;
ALTER TABLE requirement_items DROP CONSTRAINT IF EXISTS requirement_provenance;
ALTER TABLE requirement_items ADD  CONSTRAINT requirement_provenance
    CHECK ((source_document_id IS NULL) = (source_quote IS NULL));
"""

DOWNGRADE = """
ALTER TABLE requirement_items DROP CONSTRAINT IF EXISTS requirement_provenance;
ALTER TABLE requirement_items DROP COLUMN IF EXISTS source_quote;
ALTER TABLE requirement_items DROP COLUMN IF EXISTS source_document_id;
"""


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE)
