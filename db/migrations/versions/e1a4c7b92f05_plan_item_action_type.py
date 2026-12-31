"""plan_items.action_type: thao tac nguoi moi phai lam de dong muc

Revision ID: e1a4c7b92f05
Revises: d8f3b6c01e57
Create Date: 2026-10-01 00:00:00

Migration 1 đọc db/schema.sql lúc chạy nên DB mới đã có cột này; các bước ở đây idempotent
để DB cũ về cùng schema.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e1a4c7b92f05"
down_revision: str | Sequence[str] | None = "d8f3b6c01e57"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = """
ALTER TABLE plan_items ADD COLUMN IF NOT EXISTS action_type text NOT NULL DEFAULT 'check';
ALTER TABLE plan_items DROP CONSTRAINT IF EXISTS plan_items_action_type_check;
ALTER TABLE plan_items ADD  CONSTRAINT plan_items_action_type_check
    CHECK (action_type IN ('check','form','upload','evidence','system'));
"""

DOWNGRADE = """
ALTER TABLE plan_items DROP CONSTRAINT IF EXISTS plan_items_action_type_check;
ALTER TABLE plan_items DROP COLUMN IF EXISTS action_type;
"""


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE)
