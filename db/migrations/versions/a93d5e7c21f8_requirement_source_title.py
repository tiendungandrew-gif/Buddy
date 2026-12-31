"""tieu de tai lieu nguon cua yeu cau bat buoc; co synthetic cho documents

Revision ID: a93d5e7c21f8
Revises: f0c5a9d31b84
Create Date: 2026-10-02

`source_document_id` là mã corpus ('BX-START') khi rút trích từ file, hoặc uuid của `documents` khi
rút trích từ kho HR. Hai hệ không join được với nhau, nên tiêu đề được lưu kèm để hiện cho người
đọc. Idempotent; nguồn DDL: ARCHITECTURE.md §4.3.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a93d5e7c21f8"
down_revision: str | Sequence[str] | None = "f0c5a9d31b84"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        ALTER TABLE requirement_items ADD COLUMN IF NOT EXISTS source_document_title text;
        ALTER TABLE documents ADD COLUMN IF NOT EXISTS synthetic boolean NOT NULL DEFAULT false;
        """
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        ALTER TABLE documents DROP COLUMN IF EXISTS synthetic;
        ALTER TABLE requirement_items DROP COLUMN IF EXISTS source_document_title;
        """
    )
