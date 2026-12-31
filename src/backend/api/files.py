"""Trả tệp gốc HR đã tải lên.

Dùng chung cho trang HR và đường nhân viên mở nguồn của một trích dẫn, để hai nơi không
lệch nhau về tên tệp hay về việc tệp nào mở thẳng, tệp nào tải về.
"""

import unicodedata
from urllib.parse import quote

# Tệp HR tải lên chỉ có các kiểu cố định (đặt lúc nhập theo đuôi tệp), không có HTML/SVG, nên mở thẳng
# trong tab là an toàn. Markdown gửi dưới dạng text/plain vì trình duyệt tải text/markdown về
# thay vì hiện ra, mà mục đích của nút này là ĐỐI CHIẾU đoạn với bản gốc, không phải để tải.
_INLINE = {"application/pdf": "application/pdf",
           "text/plain": "text/plain; charset=utf-8",
           "text/markdown": "text/plain; charset=utf-8"}


def source_file_headers(filename: str, content_type: str) -> dict[str, str]:
    """Content-Type + Content-Disposition mang theo ĐÚNG tên tệp gốc.

    Thiếu `filename=` thì trình duyệt đặt tên theo đoạn cuối URL — ra một tệp tên 'file' không
    đuôi, không mở được. Tên tiếng Việt đi ở `filename*` (RFC 5987); `filename` ASCII giữ lại
    cho trình duyệt cũ, bỏ dấu ngoặc kép để không vỡ cú pháp header.
    """
    inline = _INLINE.get(content_type)
    ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode() or "tai-lieu"
    disposition = "inline" if inline else "attachment"
    return {
        "Content-Type": inline or content_type,
        "Content-Disposition": (
            f'{disposition}; filename="{ascii_name.replace(chr(34), "")}"; '
            f"filename*=UTF-8''{quote(filename, safe='')}"
        ),
        # content_type lấy từ bảng cố định lúc nhập, nhưng chặn sniff vẫn là thói quen đúng.
        "X-Content-Type-Options": "nosniff",
    }
