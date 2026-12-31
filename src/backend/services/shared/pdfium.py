"""Khoá cho pdfium (pypdfium2) trong tiến trình backend.

pdfium không an toàn đa luồng: hai luồng cùng mở/render PDF làm cả tiến trình crash (SIGTRAP, mã 133),
không để lại traceback — container khởi động lại, mọi request đang chạy nhận 5xx. Backend gọi pdfium từ
`asyncio.to_thread` (xem trước + nhập tài liệu, ảnh thẻ từ CV) và OCR song song nhiều trang, nên mọi chỗ
gọi pdfium trong tiến trình phải giữ khoá này. Worker đọc CV chạy tiến trình riêng nên không cần.
"""

import threading

PDFIUM_LOCK = threading.Lock()
