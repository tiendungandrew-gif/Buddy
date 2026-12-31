"""schema ban dau tu ARCHITECTURE section 4.3

Revision ID: 4f3ae79e3ecb
Revises:
Create Date: 2026-09-23 00:08:07.005935

"""
from collections.abc import Sequence
from pathlib import Path

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '4f3ae79e3ecb'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None



def upgrade() -> None:
    """DDL nguồn ở ARCHITECTURE.md §4.3, sinh ra db/schema.sql bằng `make schema`."""
    sql = (Path(__file__).resolve().parents[2] / "schema.sql").read_text(encoding="utf-8")
    op.get_bind().exec_driver_sql(sql)  # exec_driver_sql: nhiều câu lệnh trong một lần gửi


def downgrade() -> None:
    raise RuntimeError("Migration đầu tiên — muốn bỏ schema thì dựng lại database.")
