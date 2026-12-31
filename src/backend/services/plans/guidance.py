"""Khu thực hiện của một mục, và hướng dẫn tả đúng khu đó.

Một chỗ duy nhất quyết định người mới sẽ thấy gì ở dưới phần hướng dẫn (`surface_of`), rồi
`detailed_guidance` viết chữ theo đúng quyết định đó. Trước đây mỗi cơ chế tự nhận diện mục bằng
regex tiêu đề riêng — quiz ở `learning_assessment`, đánh giá khoa ở `department_review`, đọc tài
liệu ở route — còn chữ hướng dẫn viết ở đây, nên chữ và việc lệch nhau: mục hiện ô ghi lại mà
hướng dẫn vẫn bảo "tự tích, không cần nộp gì".

Thuần, không DB không LLM: `plan_draft` gọi khi dựng lộ trình nháp, các tầng khác gọi để gác cửa.
"""
import re
from collections.abc import Mapping
from typing import Any


def needs_department_review(item: Mapping[str, Any]) -> bool:
    """Thực hành có giám sát cần khoa quyết định — cùng quyết định với `surface_of`.

    Hợp nhất từ `services/department_review.py` (11 dòng delegate) để khỏi giữ
    một module cho một hàm. Giữ shim cũ re-export để test cũ vẫn chạy.
    """
    return surface_of(dict(item)) == "department_review"

# --- Nhóm việc → cách minh chứng -------------------------------------------------------------
#
# Bảng này là chỗ duy nhất nói "việc kiểu này thì chứng minh kiểu kia". Thứ tự là thứ tự ưu tiên:
# khớp nhóm nào trước thì dùng nhóm đó, vì một việc có thể khớp nhiều từ khoá ("đối chiếu văn bằng"
# vừa là giấy tờ vừa là đối chiếu phạm vi — giấy tờ thắng, vì nó kiểm được tại nguồn phát hành).
#
# Nguyên tắc khi không chắc: ĐẨY LÊN mức mạnh hơn, không rơi xuống ghi chú. Một việc lâm sàng bị
# xếp nhầm xuống "tự ghi lại" là mất hẳn cơ chế kiểm; xếp nhầm lên mức có người xác nhận thì chỉ
# tốn thêm một lượt duyệt.
_GROUP_RULES = (
    # Giấy tờ hành nghề: kiểm được tại nguồn phát hành, nên luôn đi đường giấy tờ (OCR + đối chiếu).
    ("giay-to-hanh-nghe",
     r"giấy phép hành nghề|chứng chỉ hành nghề|cchn|đăng ký hành nghề|văn bằng|"
     r"bằng (?:đại học|tốt nghiệp|chuyên khoa)|bản gốc"),
    # Đào tạo: bằng chứng là kết quả/biên bản của đơn vị đào tạo, không phải lời tự khai.
    ("dao-tao", r"đào tạo|tập huấn|huấn luyện|khoá học|khóa học|chứng nhận hoàn thành"),
    # Đối chiếu giấy tờ / phạm vi / phân công: việc giấy tờ, nhận ra bằng ĐỘNG TỪ MỞ ĐẦU — phải đứng
    # trước nhóm thực hành, vì tiêu đề kiểu "Đối chiếu … kỹ thuật cơ sở" có chữ "kỹ thuật" nhưng
    # không ai thao tác trên người bệnh ở đây.
    ("doi-chieu-pham-vi", r"^(?:đối chiếu|xác minh|rà soát)\b"),
    # Thực hành trên người bệnh hoặc thao tác kỹ thuật: phải có người giám sát kết luận.
    ("thuc-hanh-giam-sat",
     r"thực hành|thao tác|kỹ thuật|tiêm|thủ thuật|kê đơn|chỉ định|chăm sóc người bệnh|"
     r"lấy đồng ý|quan sát|dưới giám sát|đánh giá năng lực|phòng ngừa nhiễm khuẩn"),
    # Quy trình phải nắm trước khi làm: đọc đúng bản hiện hành, rồi kiểm lại bằng câu hỏi từ nguồn.
    ("kien-thuc-quy-trinh",
     r"^(?:đọc|xem|nghiên cứu|tìm hiểu)\b|nội quy|quy chế|quy trình|sop|báo cáo sự cố|"
     r"đúng kênh|^(?:định hướng|làm quen|học (?:về|cách|quy trình))|^tham gia (?:buổi )?hướng dẫn"),
    # Gặp người, kết nối, hoà nhập: không có nguồn nào kiểm được, nên ghi lại là mức cao nhất thật.
    ("gap-nguoi-hoa-nhap", r"^(?:gặp|kết nối|giới thiệu|trao đổi với|chào)|đồng nghiệp|hoạt động"),
)
_GROUP_PATTERNS = tuple((key, re.compile(pattern, re.IGNORECASE)) for key, pattern in _GROUP_RULES)

GROUP_LABELS = {
    "giay-to-hanh-nghe": "Giấy tờ hành nghề",
    "tai-khoan-quyen": "Tài khoản và quyền truy cập",
    "dao-tao": "Đào tạo, tập huấn",
    "thuc-hanh-giam-sat": "Thực hành có giám sát",
    "doi-chieu-pham-vi": "Đối chiếu phạm vi, phân công",
    "kien-thuc-quy-trinh": "Quy định, quy trình phải nắm",
    "gap-nguoi-hoa-nhap": "Gặp người, hoà nhập",
    "he-thong-ngoai": "Việc ở hệ thống khác",
    "khac": "Chưa phân nhóm",
}


def group_of(item: dict[str, Any]) -> str:
    """Nhóm việc của một mục — khoá trong `GROUP_LABELS`. Dựa vào tín hiệu server thực sự có."""
    if item.get("topic_key") == "tai-khoan-quyen" or item.get("action_type") == "form":
        return "tai-khoan-quyen"
    if item.get("action_type") == "system" or item.get("verify_by") == "system":
        return "he-thong-ngoai"
    if (item.get("rationale") or {}).get("credential_document_type"):
        return "giay-to-hanh-nghe"
    haystack = f"{item.get('title') or ''} {item.get('description') or ''}"
    for key, pattern in _GROUP_PATTERNS:
        if pattern.search(haystack):
            return key
    return "khac"


def has_source(item: dict[str, Any]) -> bool:
    """Mục có văn bản nguồn để mở ngay trong trang (`routes/employee._checklist_source`)."""
    rationale = item.get("rationale") or {}
    return bool((rationale.get("requirement_source") or {}).get("document_id")
                or (rationale.get("citation") or {}).get("document_id"))


def surface_of(item: dict[str, Any]) -> str:
    """Người mới thấy gì ở dưới hướng dẫn: 'reading' | 'quiz' | 'department_review' | 'form' |
    'upload' | 'note' | 'external'. Suy từ nhóm việc, trừ vài tín hiệu mạnh hơn nhóm.

    Thứ tự ưu tiên khớp với thứ tự FE dựng trang (`components/employee/task-workflow.tsx`).
    """
    group, verify = group_of(item), item.get("verify_by")
    # Đang trong một vòng đánh giá của khoa thì ở lại đó, bất kể nhóm.
    if (item.get("evidence") or {}).get("department_review"):
        return "department_review"
    if group == "tai-khoan-quyen":
        return "form"
    if group == "he-thong-ngoai":
        return "external"  # kết quả do hệ thống nguồn ghi nhận, người mới không khai thay
    if group == "giay-to-hanh-nghe" or item.get("action_type") == "upload":
        return "upload"
    if group == "dao-tao":
        # Tự học thì kiểm lại bằng câu hỏi từ nguồn; có người xác nhận thì nộp biên bản/chứng nhận.
        return "quiz" if verify == "self" else "upload"
    if group == "thuc-hanh-giam-sat":
        # Mục agent tự đề xuất là tuỳ chọn, nên nó không được tạo nghĩa vụ đánh giá cho khoa —
        # cùng lý do DB chặn mục agent đặt `required`. Việc thực hành cần giám sát thật thì phải
        # nằm trong bộ yêu cầu bắt buộc do HR duyệt.
        if item.get("origin") == "agent" and not item.get("required"):
            return "note"
        return "department_review"
    if group == "kien-thuc-quy-trinh":
        # Đọc TRƯỚC, rồi kiểm lại bằng câu hỏi từ chính nguồn đó. Xác nhận "đã đọc" một mình là
        # mức yếu nhất trong cả hệ thống, nên nó chỉ mở bài ôn tập chứ không đóng mục.
        # Không có văn bản nguồn thì không đọc được gì trong trang: vào quiz luôn (quiz tự truy xuất).
        if has_source(item) and not (item.get("evidence") or {}).get("reading_receipt"):
            return "reading"
        return "quiz"
    if group == "gap-nguoi-hoa-nhap":
        return "note"
    # Chưa phân nhóm: có người xác nhận thì nộp cho họ, tự xác nhận thì ghi lại — không có ô tích.
    return "evidence" if verify == "approver" else "note"


# Mỗi khu thực hiện tả bằng chính thao tác người mới sẽ làm ở đó, không tả bằng vốn từ nội bộ.
_ACTION_TEXT = {
    "reading": "Mở văn bản ngay tại mục này, cuộn hết phần được giao rồi xác nhận đã đọc. "
               "Xác nhận đã đọc sẽ mở bài ôn tập 3 câu lấy từ chính văn bản đó; không cần chụp "
               "ảnh màn hình.",
    "quiz": "Làm bài ôn tập 3 câu ngay tại mục này; câu hỏi lấy từ tài liệu đã duyệt. "
            "Sai thì nhận bộ câu hỏi mới, hết lượt thì người phụ trách kèm trực tiếp.",
    "department_review": "Gửi công việc cho người phụ trách khoa đánh giá ngay tại mục này; "
                         "không cần chụp ảnh minh chứng.",
    "form": "Điền phiếu ngay tại mục này và theo dõi kết quả duyệt.",
    "upload": "Nộp đúng tài liệu được yêu cầu qua mục này; không gửi giấy tờ cá nhân qua chat.",
    "note": "Ghi lại ngay tại mục này: đã làm việc gì, với ai, khi nào — đính kèm tệp nếu có. "
            "Không có mục nào đóng được chỉ bằng một ô tích.",
    "evidence": "Nộp phần đã làm ngay tại mục này: ghi lại nội dung, đính kèm tệp nếu có, "
                "rồi người phụ trách kiểm và xác nhận.",
    "external": "Kết quả được hệ thống ghi nhận; nếu chưa cập nhật, báo người phụ trách.",
}
_APPROVER_TEXT = ("Người có thẩm quyền kiểm tra và xác nhận đạt; nếu chưa đạt, trao đổi nội dung "
                  "bổ sung và lịch đánh giá lại.")
# Mục tự xác nhận: nói đúng việc đóng được mục, vì mỗi khu thực hiện đóng mục bằng một việc khác.
_SELF_COMPLETION_TEXT = {
    "reading": "Xác nhận đã đọc đúng bản hiện hành rồi đạt cả 3 câu ôn tập thì mục mới hoàn "
               "thành; văn bản đổi phiên bản thì phải đọc và xác nhận lại. Trả lời đúng không "
               "đồng nghĩa đạt năng lực thực hành.",
    "quiz": "Đạt cả 3 câu ôn tập là mục chuyển sang hoàn thành; hết lượt thì người phụ trách "
            "đánh giá trực tiếp. Trả lời đúng không đồng nghĩa đạt năng lực thực hành.",
    "note": "Phần bạn ghi lại được lưu vào lộ trình và mục chuyển sang hoàn thành; người phụ "
            "trách đọc được để đối chiếu. Tự ghi không đồng nghĩa đạt năng lực thực hành.",
}


def _completion_text(surface: str, verify_by: str) -> str:
    if surface == "department_review" or verify_by == "approver":
        return _APPROVER_TEXT
    if verify_by == "system" or surface == "external":
        return "Hệ thống xác nhận kết quả theo yêu cầu đã duyệt; đọc tài liệu chưa đủ để hoàn thành."
    return _SELF_COMPLETION_TEXT.get(surface, _SELF_COMPLETION_TEXT["note"])


def detailed_guidance(item: dict[str, Any]) -> str:
    """No invented clinical procedure, contact, location or new mandatory task."""
    owner = {
        "hr": "HR", "it": "Bộ phận IT", "mentor": "Người hướng dẫn được phân công",
        "manager": "Quản lý / trưởng đơn vị được phân công",
    }.get(item.get("owner_role"), "Liên hệ HR để xác định người phụ trách")
    days = item["offset_days"]
    deadline = item.get("deadline_event") or (f"Trước ngày bắt đầu {abs(days)} ngày" if days < 0 else
                "Ngày bắt đầu nhận việc" if days == 0 else f"Sau ngày bắt đầu {days} ngày")
    surface = surface_of(item)
    action_text = _ACTION_TEXT[surface]
    completion = _completion_text(surface, item["verify_by"])
    steps = (item.get("description") or "").strip()
    if not steps:
        steps = (f"1. Xem hướng dẫn đã được đơn vị duyệt cho việc: {item['title']}.\n"
                 "2. Nếu chưa có hướng dẫn hoặc chưa rõ phạm vi, hỏi người phụ trách trước khi thực hiện.\n"
                 "3. Thực hiện theo hướng dẫn được giao, rồi làm phần bên dưới hướng dẫn này.")
    elif "\n" not in steps:
        steps = ("1. Xem hướng dẫn đã được đơn vị duyệt; nếu chưa rõ cách thực hiện, hỏi người phụ trách.\n"
                 f"2. {steps}\n3. Làm phần ngay bên dưới hướng dẫn này để ghi nhận kết quả.")
    heading = f"Việc cần làm: {item['title']}\n\nCách thực hiện:\n"
    policy = (f"\n\nNgười phụ trách: {owner}\nHạn hoàn thành: {deadline}\n\n"
              f"Làm ở đâu: {action_text}\n\nĐiều kiện hoàn thành: {completion}")
    note = "\n(Hướng dẫn còn tiếp; xem toàn bộ tài liệu nguồn hoặc hỏi người phụ trách.)"
    if len(heading + steps + policy) > 5000:
        steps = steps[:max(0, 5000 - len(heading) - len(policy) - len(note))] + note
    return heading + steps + policy
