"""Gộp ba nhánh migration của ba PR merge cùng ngày thành một head.

Ba PR cùng nhận `c842f1e90a31` làm cha: `a7d1c4b80e52` (trạng thái câu trả lời của chat),
`d93a4e1f8b20` (cờ OCR cho CV) và `e8f9a0b1c2d3` (bắt buộc đổi mật khẩu lần đầu). Ba head thì
`alembic upgrade head` dừng với lỗi "Multiple head revisions are present", và entrypoint của
Docker chạy `alembic upgrade head && uvicorn` nên backend không khởi động được. Bản này không
đổi schema, chỉ nối ba nhánh lại.
"""

revision = "c408cca17939"
down_revision = ("a7d1c4b80e52", "d93a4e1f8b20", "e8f9a0b1c2d3")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
