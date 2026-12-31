"""Lưu Markdown trung gian của tệp tải lên: đúng bản chunker đã đọc.

PDF → Markdown (giữ trang, tiêu đề, bảng, cách đọc từng trang) là bước 5 của luồng nhập: HR đối chiếu nó
trước khi phát hành, và màn xem/so sánh phiên bản, trích xuất bộ yêu cầu đọc nó thay vì ghép lại chunk.
Dòng cũ để NULL: các chỗ đọc lùi về ghép chunk như trước.
"""

from alembic import op

revision = "b7d41e2a9c50"
down_revision = "c408cca17939"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE knowledge_uploads ADD COLUMN IF NOT EXISTS markdown text")


def downgrade():
    op.execute("ALTER TABLE knowledge_uploads DROP COLUMN IF EXISTS markdown")
