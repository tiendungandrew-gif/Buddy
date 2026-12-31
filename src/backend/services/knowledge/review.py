"""Hai thứ HR cần trước khi bấm phát hành: số phiên bản kế tiếp, và bản mới khác bản cũ chỗ nào.

Trước đây trang đợt cập nhật chỉ liệt kê tên tài liệu, nên HR phát hành mà không thấy nội dung
đổi gì — xem lại phải tự mở hai tệp. Dữ liệu để so sánh đã có sẵn: bản cũ không bị xoá khi phát
hành, nó chuyển `status='superseded'` và `doc_chunks` vẫn còn nguyên.

Không thêm dependency: `difflib` là stdlib và repo đã dùng ở `services/credential_rules.py`.
"""

import re
from difflib import SequenceMatcher, unified_diff

#: Số dòng ngữ cảnh quanh mỗi chỗ đổi. 3 là mặc định của `diff`, đủ để biết đoạn nào mà không
#: kéo cả tài liệu vào phản hồi.
DIFF_CONTEXT = 3
#: Chặn trên cho phản hồi. Một quy định dài vài trăm trang mà viết lại toàn bộ thì diff vô nghĩa
#: với người đọc — nói thẳng là viết lại còn hữu ích hơn.
#: ponytail: cắt cứng; phân trang diff nếu HR thật sự cần đọc hết một bản viết lại.
MAX_DIFF_LINES = 400
#: Số nguyên ở cuối chuỗi phiên bản: "v1.0" → 0, "2024-rev2" → 2, "3" → 3.
_TRAILING_NUMBER = re.compile(r"^(?P<prefix>.*?)(?P<number>\d+)(?P<suffix>\D*)$", re.DOTALL)


def next_version(latest: str | None, *, version_count: int = 0) -> str:
    """Số phiên bản kế tiếp, suy từ nhãn của bản mới nhất.

    Tăng số nguyên ở CUỐI chuỗi và giữ nguyên phần còn lại, nên "v1.0" ra "v1.1", "v2" ra "v3",
    "2024-rev2" ra "2024-rev3". Nhãn không có số nào ("bản gốc") thì đếm theo số bản đã có.

    Đây chỉ là nhãn cho người đọc. Thứ tự hiệu lực thật do `effective_from` quyết định
    (`published_version_filter`): một quy định hiệu lực từ 01/01 nạp sau một quy định hiệu lực từ
    01/03 vẫn là bản cũ hơn. Lấy số tăng dần làm khoá sắp thứ tự sẽ phá đúng chỗ đó.
    """
    label = (latest or "").strip()
    if not label:
        return "1"
    match = _TRAILING_NUMBER.match(label)
    if match is None:
        return f"{label} ({max(version_count, 1) + 1})"
    return f"{match['prefix']}{int(match['number']) + 1}{match['suffix']}"


def _lines(content: str) -> list[str]:
    """Bỏ dòng trắng và khoảng trắng đầu/cuối: cắt lại chunk làm xê dịch chỗ ngắt dòng, mà đó
    không phải thay đổi nội dung — để nguyên thì diff đầy nhiễu không ai đọc được."""
    return [line.strip() for line in (content or "").splitlines() if line.strip()]


def diff_documents(previous: str, current: str) -> dict:
    """Diff dạng unified giữa hai bản, kèm vài con số để HR biết mức độ thay đổi.

    `similarity` là của `SequenceMatcher` trên toàn văn: nó phân biệt "sửa một câu" với "viết lại
    cả tài liệu", điều mà số dòng thêm/bớt một mình không nói được.
    """
    before, after = _lines(previous), _lines(current)
    rows = list(unified_diff(before, after, fromfile="bản trước", tofile="bản mới",
                             n=DIFF_CONTEXT, lineterm=""))
    body = rows[2:] if len(rows) > 2 else []  # hai dòng đầu là tên hai bên, FE tự hiện tiêu đề
    return {
        "added": sum(1 for row in body if row.startswith("+")),
        "removed": sum(1 for row in body if row.startswith("-")),
        "similarity": round(SequenceMatcher(None, before, after).ratio() * 100),
        "identical": not body,
        "truncated": len(body) > MAX_DIFF_LINES,
        "lines": body[:MAX_DIFF_LINES],
    }


def demo() -> None:
    assert next_version(None) == "1" and next_version("") == "1"
    assert next_version("v1.0") == "v1.1"
    assert next_version("v1") == "v2"
    assert next_version("9") == "10"
    assert next_version("2024-rev2") == "2024-rev3"
    assert next_version("Phiên bản 2 (bổ sung)") == "Phiên bản 3 (bổ sung)"
    assert next_version("bản gốc", version_count=1) == "bản gốc (2)"

    same = diff_documents("Điều 1. Rửa tay.", "Điều 1. Rửa tay.")
    assert same["identical"] and same["similarity"] == 100 and not same["lines"]

    changed = diff_documents("Điều 1. Rửa tay.\nĐiều 2. Khẩu trang.",
                             "Điều 1. Rửa tay sáu bước.\nĐiều 2. Khẩu trang.")
    assert not changed["identical"] and changed["added"] == 1 and changed["removed"] == 1
    assert any(row.startswith("+Điều 1. Rửa tay sáu bước.") for row in changed["lines"])
    # Xê dịch dòng trắng không phải thay đổi nội dung.
    assert diff_documents("Điều 1.\n\n\nĐiều 2.", "Điều 1.\nĐiều 2.")["identical"]
    print("knowledge_review ok")


if __name__ == "__main__":
    demo()
