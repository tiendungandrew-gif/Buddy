"""Rà soát tệp HR vừa thả vào, trước khi HR điền form.

Chỉ ĐỀ XUẤT: tên tài liệu và chủ đề trả về là bản nháp HR sửa được, không ghi gì vào DB.
Cái quyết định vẫn là `import_document` lúc bấm nhập.

Ba thứ trả sớm, đáng giá nhất lúc này:
  - tệp có đọc được không (PDF scan, DOCX hỏng) — biết ngay lúc thả, không phải sau khi điền xong
  - tệp có câu giống chỉ thị cho trợ lý không — cũng vậy
  - tên và chủ đề điền sẵn, để thả 10 tệp không phải gõ 20 ô: chủ đề = tên tài liệu, không gọi LLM
    (LLM chậm từng làm cả bước quét 504; HR đổi chủ đề sang cái đã có bằng gợi ý ở ô nhập)
"""

import asyncio
import re

from backend.security import injection_reason
from backend.services.pipeline.extract import extract_archive, extract_document

# Rà sớm câu giống chỉ thị ở trang đầu; `import_document` rà lại toàn văn lúc nhập.
SAMPLE_CHARS = 2000
# ZIP: đọc vài tệp đầu là đủ rà, không cần đọc hết 50 tệp.
ARCHIVE_PEEK = 5
# Tên nằm ở trang đầu. Mỗi trang PDF lỗi glyph tốn ~1.5s OCR vá dấu, nên chỉ đọc đúng trang chứa tên.
PREVIEW_PAGES = 1
_NOISE = re.compile(r"^[#*\s>_-]+|[#*\s_-]+$")


def heading_title(text: str, fallback: str) -> str:
    """Dòng chữ đầu tiên có nghĩa, bỏ dấu markdown và marker nguồn PDF. Luôn chạy được, không cần LLM."""
    for line in text.splitlines():
        if line.strip().startswith("<!--"):
            continue
        cleaned = _NOISE.sub("", line).strip()
        if len(cleaned) >= 3:
            return cleaned[:150]
    return fallback[:150]


def _read(filename: str, data: bytes) -> tuple[str, str]:
    """(văn bản mẫu, tên dự phòng). ZIP đọc vài tệp đầu: cả thư mục dùng chung một chủ đề."""
    stem = filename.rsplit(".", 1)[0] or filename
    if filename.lower().endswith(".zip"):
        entries, _ = extract_archive(data)
        text = "\n\n".join(extract_document(name, body, max_pages=PREVIEW_PAGES)
                           for name, body in entries[:ARCHIVE_PEEK])
        # Tiêu đề của ZIP không dùng tới — mỗi tệp bên trong lấy tên theo đường dẫn của nó.
        return text, stem
    text = extract_document(filename, data, max_pages=PREVIEW_PAGES)
    return text, heading_title(text, stem)


async def inspect(filename: str, data: bytes) -> dict:
    """{title, topic, blocked} cho một tệp hoặc một ZIP. Lỗi đọc ném lên để HR biết ngay."""
    text, title = await asyncio.to_thread(_read, filename, data)
    blocked = injection_reason(text[:SAMPLE_CHARS])
    if blocked:
        # Rà sớm nên HR biết trước khi điền form; `import_document` vẫn chặn lần nữa lúc nhập.
        return {"title": title, "topic": "", "blocked": blocked}
    return {"title": title, "topic": title[:120], "blocked": None}  # 120 = maxLength ô chủ đề ở FE
