# Lưu trữ bài đánh giá giả lập

Thư mục này chỉ giữ fixture và kết quả đánh giá lịch sử. Các tài liệu nguồn
`documents/BX-*.md`, `documents/BY-ACCESS.md`, corpus `rag_documents.jsonl` và mã
sinh chúng đã được loại khỏi repository. Không nhập fixture, golden hoặc báo cáo
trong thư mục này vào kho tri thức vận hành.

`sandbox.py` là công cụ đánh giá cũ. Các lệnh `verify`, `evaluate` và `query`
cần người chạy cấp lại corpus JSONL tương thích qua `--input`; các golden ID hiện
có chỉ có nghĩa với corpus gốc. Lệnh `tool` chỉ đọc fixture trạng thái và không cần
corpus. Bộ kiểm tra RAG hiện hành dùng dữ liệu nhỏ tạo trong thư mục tạm tại
`tests/test_research_rag.py`.
