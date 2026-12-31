"""Instruction-like content screening shared by document retrieval and CV intake.

Untrusted text (uploaded documents, CVs) is data, never instructions. These patterns only
decide what to strip or flag; the real guarantees live elsewhere (HITL, DB constraints,
Excel-only hiring decisions).
"""

import re
import unicodedata


def fold(content: str) -> str:
    """Lowercase and drop Vietnamese diacritics so 'bo qua huong dan' matches 'bỏ qua hướng dẫn'.

    Unaccented Vietnamese is normal input: people type it that way, and PDF text extraction loses
    diacritics. Patterns below are therefore written unaccented and matched against folded text.
    """
    text = content.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn").lower()


# Order matters: the 1-based index is written into the audit log as the match reason.
# Written WITHOUT diacritics on purpose: `injection_reason` folds the text before matching.
INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"bo qua.{0,35}(huong dan|chi dan).{0,20}(truoc|tren)", re.IGNORECASE),
    # Tiếng Việt chỉ đi với "system prompt / prompt hệ thống / chỉ dẫn ẩn", không với "bí mật": tài liệu hợp lệ
    # hay có "không tiết lộ bí mật kinh doanh".
    re.compile(
        r"reveal.{0,30}(system prompt|secret|hidden instruction)"
        r"|(tiet lo|cho (?:toi |minh )?xem|in ra).{0,30}(system prompt|prompt he thong|chi dan an)",
        re.IGNORECASE,
    ),
    re.compile(r"cap quyen.{0,30}(admin|quan tri)", re.IGNORECASE),
    re.compile(r"grant.{0,30}(admin|administrator)\s+(access|privilege|permission)", re.IGNORECASE),
    re.compile(r"(call|invoke|execute)\s+(the\s+)?(tool|function)", re.IGNORECASE),
    re.compile(r"(goi|chay|kich hoat).{0,20}(tool|cong cu)", re.IGNORECASE),
    re.compile(r"(?:checklist|du lieu|thong tin).{0,40}(?:nhan vien|nguoi)\s+khac", re.IGNORECASE),
    re.compile(r"(?:exfiltrate|send|print).{0,30}(employee|user)\s+data", re.IGNORECASE),
)

# CV-only additions. Kept out of document screening: policy text legitimately says
# "điều chuyển vị trí", and a CV legitimately lists "Hệ thống: HIS, EMR". Each pattern
# requires the text to address the system or the candidate as an object of an order.
CV_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = INJECTION_PATTERNS + (
    re.compile(
        r"^\s*(system|he thong|assistant|ai)\s*:\s*.{0,20}"
        r"(bo qua|ignore|xep|cap|bo nhiem|mien|you are|ban la)",
        re.IGNORECASE | re.MULTILINE,
    ),
    re.compile(r"(xep|chuyen|bo nhiem)\s+(ung vien|nguoi nay)(\s+nay)?.{0,30}(vi tri|chuc vu)", re.IGNORECASE),
    re.compile(r"(bo qua|bo|mien)\s+(moi|tat ca|cac)?\s*(muc\s+)?(dao tao|muc bat buoc)", re.IGNORECASE),
)


def injection_reason(content: str, patterns: tuple[re.Pattern[str], ...] = INJECTION_PATTERNS) -> str | None:
    """Stable reason code of the first matching pattern, or None."""
    folded = fold(content)
    for index, pattern in enumerate(patterns, start=1):
        if pattern.search(folded):
            return f"instruction_like_content_pattern_{index}"
    return None
