"""Một mục hiện ra khu thực hiện nào — quyết định một lần ở server (spec: hướng dẫn phải tả
đúng khu thực hiện bên dưới nó)."""

import pytest

from backend.services.plans.assessment import is_guided_learning
from backend.services.plans.guidance import (
    GROUP_LABELS,
    detailed_guidance,
    group_of,
    needs_department_review,
    surface_of,
)

SOURCE = {"requirement_source": {"document_id": "doc-1", "quote": "Câu trích từ tài liệu."}}


def item(**overrides):
    return {"title": "Gặp người hướng dẫn", "action_type": "check", "verify_by": "self",
            "description": "Gặp tại khoa.", "offset_days": 1, "owner_role": "mentor",
            "deadline_event": None, **overrides}


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        # Đọc được ngay trong trang chỉ khi mục có văn bản nguồn; không có thì không ai đọc được
        # gì, nên chuyển sang bài ôn tập (quiz tự truy xuất tài liệu trong phạm vi).
        ({"title": "Đọc nội quy lao động", "rationale": SOURCE}, "reading"),
        ({"title": "Tìm hiểu quy trình tiếp nhận", "rationale": SOURCE}, "reading"),
        ({"title": "Đọc quy chế", "action_type": "evidence", "verify_by": "approver",
          "rationale": SOURCE}, "reading"),
        ({"title": "Đọc nội quy lao động"}, "quiz"),
        ({"title": "Làm quen hệ thống hồ sơ bệnh án"}, "quiz"),
        # Đào tạo: tự học thì kiểm lại bằng câu hỏi, có người xác nhận thì nộp biên bản/chứng nhận.
        ({"title": "Hoàn thành đào tạo an toàn"}, "quiz"),
        ({"title": "Hoàn thành đào tạo an toàn", "action_type": "evidence", "verify_by": "approver"}, "upload"),
        ({"title": "Trao đổi về thực hành tiêm an toàn"}, "department_review"),
        ({"evidence": {"department_review": {"status": "pending"}}}, "department_review"),
        ({"title": "Xin tài khoản HIS", "action_type": "form", "verify_by": "approver"}, "form"),
        ({"title": "Nộp bản gốc chứng chỉ", "action_type": "upload", "verify_by": "approver"}, "upload"),
        ({"title": "Hoàn thành khoá học", "action_type": "system", "verify_by": "system"}, "external"),
        ({"title": "Gặp điều dưỡng trưởng khoa"}, "note"),
    ],
)
def test_surface_of_each_kind_of_task(overrides, expected):
    assert surface_of(item(**overrides)) == expected


def test_the_two_gates_read_the_same_decision():
    """Quiz và đánh giá khoa từng có regex riêng; giờ phải cùng một nguồn với hướng dẫn."""
    quiz = item(title="Làm quen hệ thống hồ sơ bệnh án")
    practice = item(title="Trao đổi về thực hành tiêm an toàn")
    assert is_guided_learning(quiz) and not is_guided_learning(practice)
    assert needs_department_review(practice) and not needs_department_review(quiz)


@pytest.mark.parametrize(
    ("overrides", "must_say"),
    [
        ({"title": "Đọc nội quy lao động", "rationale": SOURCE}, "Mở văn bản ngay tại mục này"),
        ({"title": "Làm quen hệ thống hồ sơ bệnh án"}, "Làm bài ôn tập 3 câu ngay tại mục này"),
        ({"title": "Trao đổi về thực hành tiêm an toàn"}, "Gửi công việc cho người phụ trách khoa"),
        ({"title": "Gặp điều dưỡng trưởng khoa"}, "Ghi lại ngay tại mục này"),
    ],
)
def test_guidance_describes_the_surface_the_person_will_see(overrides, must_say):
    """Hướng dẫn ở trên phải nói đúng việc làm được ở dưới — không còn câu 'tự tích'."""
    text = detailed_guidance(item(**overrides))
    assert must_say in text
    assert "Tự xác nhận đã thực hiện mục này" not in text


# Bảng "việc kiểu này → chứng minh kiểu kia", chốt trên đúng 9 yêu cầu bắt buộc thật trong DB
# (bộ "Y học cổ truyền", đều verify_by=approver và có tài liệu nguồn) cùng mục agent sinh riêng.
# Nguyên tắc: không yêu cầu bắt buộc nào được rơi xuống "tự ghi lại".
MANDATORY = [
    ("Hoàn thành huấn luyện an toàn, vệ sinh lao động", "dao-tao", "upload"),
    ("Xác minh giấy phép hành nghề và điều kiện hành nghề", "giay-to-hanh-nghe", "upload"),
    ("Xác minh đăng ký hành nghề tại đúng cơ sở, địa điểm và thời gian", "giay-to-hanh-nghe", "upload"),
    ("Đối chiếu phạm vi cá nhân, kỹ thuật cơ sở và phân công", "doi-chieu-pham-vi", "evidence"),
    ("Đối chiếu văn bằng chuyên môn phù hợp chức danh được giao", "giay-to-hanh-nghe", "upload"),
    ("Thực hành phòng ngừa nhiễm khuẩn theo vị trí làm việc", "thuc-hanh-giam-sat", "department_review"),
    ("Nhận diện và báo cáo sự cố y khoa đúng kênh", "kien-thuc-quy-trinh", "reading"),
    ("Xác nhận cách lấy đồng ý và ghi hồ sơ cho kỹ thuật được giao", "thuc-hanh-giam-sat", "department_review"),
    ("Đánh giá kê đơn và chỉ định theo quyền được phân công", "thuc-hanh-giam-sat", "department_review"),
]
PERSONAL = [
    ("Làm quen hồ sơ bệnh án và quy trình cập nhật tại cơ sở", "kien-thuc-quy-trinh", "quiz"),
    ("Kết nối với các vai trò phối hợp trong chăm sóc tại khoa", "gap-nguoi-hoa-nhap", "note"),
    ("Hỏi HR về hoạt động cầu lông phù hợp để kết nối đồng nghiệp", "gap-nguoi-hoa-nhap", "note"),
    # Mục tuỳ chọn không được tạo nghĩa vụ đánh giá cho khoa, dù tiêu đề nói "thực hành".
    ("Thực hành ghi nhận diễn biến trên hệ thống hồ sơ bệnh án", "thuc-hanh-giam-sat", "note"),
]


@pytest.mark.parametrize(("title", "group", "surface"), MANDATORY)
def test_mandatory_requirements_never_close_on_a_self_written_note(title, group, surface):
    required = item(title=title, action_type="evidence", verify_by="approver", origin="requirement",
                    required=True, rationale={"requirement_source": {"document_id": "doc-1"}})
    assert group_of(required) == group
    assert surface_of(required) == surface
    assert surface not in ("note", "check")


@pytest.mark.parametrize(("title", "group", "surface"), PERSONAL)
def test_personal_items_stay_light_but_still_record_something(title, group, surface):
    personal = item(title=title, origin="agent", required=False, rationale=None)
    assert group_of(personal) == group
    assert surface_of(personal) == surface


def test_every_group_has_a_label():
    assert set(GROUP_LABELS) >= {group for _, group, _ in MANDATORY + PERSONAL}


def test_reading_opens_the_quiz_instead_of_closing_the_item():
    """Xác nhận đã đọc là mức yếu nhất, nên nó chỉ mở bài ôn tập từ chính văn bản vừa đọc."""
    unread = item(title="Nhận diện và báo cáo sự cố y khoa đúng kênh", rationale=SOURCE)
    assert surface_of(unread) == "reading"
    acknowledged = {**unread, "evidence": {"reading_receipt": {"document_id": "doc-1", "progress": 100}}}
    assert surface_of(acknowledged) == "quiz"
    # Và hướng dẫn phải nói trước điều đó, không để người đọc tưởng tick xong là hết việc.
    guidance = detailed_guidance(unread)
    assert "mở bài ôn tập 3 câu" in guidance
    assert "đạt cả 3 câu ôn tập thì mục mới hoàn thành" in guidance
