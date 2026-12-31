"""hop nhat hai nhanh migration: requirement provenance va knowledge uploads

Revision ID: f0c5a9d31b84
Revises: e1a4c7b92f05, e2f7c4a8b109
Create Date: 2026-10-01

Hai nhánh cùng mọc từ c4e1a7d2b9f3 nên `alembic upgrade head` báo "Multiple head revisions":

    c4e1a7d2b9f3 -> d8f3b6c01e57 (xuất xứ yêu cầu) -> e1a4c7b92f05 (action_type)
    c4e1a7d2b9f3 -> e2f7c4a8b109 (knowledge_uploads)

Hai nhánh sửa những bảng khác nhau nên thứ tự áp dụng không quan trọng; revision này chỉ nối
chúng lại, không có DDL riêng.
"""

from collections.abc import Sequence

revision: str = "f0c5a9d31b84"
down_revision: str | Sequence[str] | None = ("e1a4c7b92f05", "e2f7c4a8b109")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Không có DDL: chỉ hợp nhất hai nhánh."""


def downgrade() -> None:
    """Không có DDL: tách lại thành hai nhánh."""
