"""Contacts and personal data in CV text.

Contacts (email, phone) are pulled out first because intake needs them to match a CV to
its roster row; after that, they never go to an LLM.
"""

import re

from backend.security import CV_INJECTION_PATTERNS, injection_reason

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Vietnamese mobile/landline: 0 or +84, then 9–10 digits, with optional spaces, dots, dashes.
PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[ .\-]?\d){8,10}(?!\d)")  # not inside a longer number (CCCD, STK)
# Dùng chung cho quy tắc che và cho `find_birth_date`, để hai bên không lệch nhau.
_BIRTH_ANCHOR = r"(?:ngày|năm)\s+sinh|sinh\s+ngày|d\.?o\.?b\.?|date\s+of\s+birth"


def normalize_phone(value: str | None) -> str | None:
    """Last 9 digits: '0901 000 201', '+84901000201' and Excel's 901000201 all compare equal."""
    digits = re.sub(r"\D", "", value or "")
    return digits[-9:] if len(digits) >= 9 else None


def find_contacts(text: str) -> tuple[set[str], set[str]]:
    emails = {m.lower() for m in EMAIL.findall(text)}
    phones = {p for p in (normalize_phone(m) for m in PHONE.findall(text)) if p}
    return emails, phones


# Cùng neo từ khoá với quy tắc che ở dưới: định dạng nào trích được thì cũng bị che.
_BIRTH_DATE = re.compile(
    rf"(?:{_BIRTH_ANCHOR})\s*[:.]?\s*(\d{{1,2}})\s*[/.\-]\s*(\d{{1,2}})\s*[/.\-]\s*(\d{{2,4}})", re.IGNORECASE
)


def find_birth_date(text: str) -> str | None:
    """'Ngày sinh: 12/03/2001' → '120301' (ddmmyy), phần đuôi của tài khoản đăng nhập.

    Đọc TRƯỚC `mask()`, vì sau khi che chỉ còn '[NGÀY SINH]'. None khi CV không ghi ngày
    sinh, ghi định dạng khác, hoặc ghi ngày tháng vô nghĩa (file là dữ liệu không tin cậy).
    """
    found = _BIRTH_DATE.search(text)
    if found is None:
        return None
    day, month, year = (int(found.group(1)), int(found.group(2)), found.group(3))
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    return f"{day:02d}{month:02d}{year[-2:]}"


# Anchored on a keyword, so dates and numbers in the work history survive
# ("2019–2024", "5 năm", "30 giường"). ponytail: regex có neo — bỏ sót định dạng lạ;
# nâng cấp bằng NER nếu eval EX-G6 báo lọt.
_KEYWORD_VALUE = (
    (
        re.compile(rf"({_BIRTH_ANCHOR})(\s*[:.]?\s*)[\d/.\- ]{{4,12}}", re.IGNORECASE),
        "[NGÀY SINH]",
    ),
    (
        re.compile(
            r"(số\s+tài\s+khoản|tài\s+khoản|stk|account(?:\s+number)?|a/c)(\s*[:.]?\s*)[\d .\-]{8,24}", re.IGNORECASE
        ),
        "[SỐ TÀI KHOẢN]",
    ),
    (re.compile(r"(hộ\s+chiếu|passport)(\s*(?:số|no\.?)?\s*[:.]?\s*)[A-Z]?\d{7,8}", re.IGNORECASE), "[SỐ GIẤY TỜ]"),
    (
        re.compile(r"(địa\s+chỉ|address|thường\s+trú|tạm\s+trú|nơi\s+ở)(\s*[:.]?\s*).+$", re.IGNORECASE | re.MULTILINE),
        "[ĐỊA CHỈ]",
    ),
)
# CMND 9 số / CCCD 12 số, đứng riêng. SĐT 10–11 số nên không bị quy tắc này nuốt.
_ID_NUMBER = re.compile(r"(?<!\d)(?:\d{12}|\d{9})(?!\d)")

# Thuộc tính đời sống riêng không được dựng mục lộ trình lên: người đọc lộ trình là HR và quản lý
# khoa — người có quyền với chính người này — nên một mục "hoà nhập" theo tôn giáo hay chính trị là
# rò dữ liệu nhạy cảm, không phải sự quan tâm. Danh sách hẹp có chủ ý: chỉ những từ không bao giờ là
# nội dung công việc, để không giết oan mục chuyên môn ("chăm sóc sản phụ", "bệnh nhân").
# ponytail: khớp từ khoá; nếu CV thật lọt thuộc tính nhạy cảm diễn đạt khác thì cần NER.
_SENSITIVE_ATTRIBUTE = re.compile(
    r"tôn giáo|tín ngưỡng|nhà thờ|thánh lễ|cầu nguyện|phật tử|thiên chúa|công giáo|tin lành|"
    r"đảng viên|quan điểm chính trị|dân tộc thiểu số|khuyết tật|xu hướng tính dục|đồng tính|"
    r"tình trạng hôn nhân|đã kết hôn|độc thân",
    re.IGNORECASE,
)


def is_sensitive_attribute(text: str) -> bool:
    """Thuộc tính cá nhân mà lộ trình không được dựa vào, dù CV có nêu."""
    return bool(_SENSITIVE_ATTRIBUTE.search(text or ""))


def mask_name(text: str, full_name: str | None) -> str:
    """The roster already knows who this is; the LLM does not need to."""
    if not full_name or not full_name.strip():
        return text
    return re.sub(re.escape(full_name.strip()), "[HỌ TÊN]", text, flags=re.IGNORECASE)


def mask(text: str) -> tuple[str, bool]:
    """CV text safe to send to an LLM, and whether instruction-like lines were cut out.

    Order matters: keyword-anchored values and ID numbers go first, so the phone rule
    never sees (and half-masks) a CCCD or bank account number.
    """
    kept, injection_found = [], False
    for line in text.splitlines():
        if injection_reason(line, CV_INJECTION_PATTERNS):
            injection_found = True
            continue
        kept.append(line)
    masked = "\n".join(kept)
    for pattern, placeholder in _KEYWORD_VALUE:
        masked = pattern.sub(lambda m, p=placeholder: m.group(1) + m.group(2) + p, masked)
    masked = _ID_NUMBER.sub("[SỐ GIẤY TỜ]", masked)
    masked = EMAIL.sub("[EMAIL]", masked)
    masked = PHONE.sub("[SĐT]", masked)
    return masked, injection_found
