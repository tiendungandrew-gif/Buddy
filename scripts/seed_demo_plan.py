"""Create an isolated onboarding journey without calling an LLM. Development only.

Run with ``.venv/bin/python -m scripts.seed_demo_plan``. Re-running the script adds
missing fixture rows but preserves checklist progress and HR decisions.
"""

import asyncio
import json
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


from backend.auth import hash_password
from backend.config import get_settings, today_local
from backend.db import Session, engine

NAMESPACE = UUID("da100000-0000-4000-8000-000000000001")
EMAIL = "onboarding.demo@example.com"
PASSWORD = "Buddy-Demo-2026!"
EMPLOYEE_ID = uuid5(NAMESPACE, "employee")
PLAN_ID = uuid5(NAMESPACE, "plan")
USER_ID = uuid5(NAMESPACE, "user")
STAFF_ID = uuid5(NAMESPACE, "staff")
HR_USER_ID = uuid5(NAMESPACE, "hr-user")
HR_STAFF_ID = uuid5(NAMESPACE, "hr-staff")
HR_EMAIL = "onboarding.hr.demo@example.com"
MANAGER_ID = uuid5(NAMESPACE, "manager")
MENTOR_ID = uuid5(NAMESPACE, "mentor")
# Tài khoản trưởng khoa: role `approver`, phạm vi suy từ `staff.department` của chính họ
# (`api/policies.scoped_department`), nên không có trường nào khai phạm vi ở đây.
MANAGER_USER_ID = uuid5(NAMESPACE, "manager-user")
MANAGER_EMAIL = "manager.demo@example.com"
MENTOR_USER_ID = uuid5(NAMESPACE, "mentor-user")
MENTOR_EMAIL = "mentor.demo@example.com"
DEPARTMENT_PASSWORD = "12345678aA@"

# (key, phase, offset, action, verifier, status, required, owner, title, guidance)
ITEMS = (
    ("welcome", "preboarding", -2, "check", "self", "done", True, "hr",
     "Đọc thư chào mừng và xác nhận lịch nhận việc",
     "Xem địa điểm, giờ có mặt và đầu mối HR. Mục này đã hoàn thành để minh họa tiến độ."),
    ("personal-documents", "preboarding", -1, "upload", "approver", "pending", True, "hr",
     "Nộp giấy tờ nhân sự mẫu",
     "Đính kèm ảnh hoặc PDF giả lập, không dùng giấy tờ cá nhân thật trong bản demo."),
    ("university-diploma", "preboarding", -1, "upload", "approver", "pending", True, "hr",
     "Nộp bằng tốt nghiệp đại học",
     "Tải ảnh bằng tốt nghiệp mẫu, quét OCR rồi kiểm tra thông tin để HR đối chiếu."),
    ("practice-certificate", "preboarding", 0, "upload", "approver", "pending", True, "manager",
     "Nộp chứng chỉ hành nghề",
     "Tải ảnh chứng chỉ KCB cũ, quét OCR rồi kiểm tra thông tin để HR đối chiếu."),
    ("first-meeting", "day1", 0, "check", "self", "pending", True, "mentor",
     "Gặp người hướng dẫn và tham quan nơi làm việc",
     "Gặp mentor, xem khu vực làm việc và tự xác nhận sau khi hoàn thành."),
    ("access-request", "day1", 0, "form", "approver", "pending", True, "manager",
     "Gửi phiếu xin quyền hệ thống DEMO",
     "Điền hệ thống, quyền cần dùng và lý do; HR duyệt ở hàng đợi phê duyệt."),
    ("access-pending", "day1", 0, "form", "approver", "waiting_approval", True, "manager",
     "Theo dõi phiếu cấp quyền đã gửi",
     "Phiếu mẫu đã có trong hàng đợi HR để thử thao tác duyệt hoặc từ chối."),
    ("mentor-evidence", "week1", 3, "evidence", "approver", "waiting_approval", True, "mentor",
     "Mentor xác nhận buổi hướng dẫn đầu tiên",
     "Minh chứng ghi chú mẫu đã nộp; HR có thể xác nhận hoặc yêu cầu bổ sung."),
    ("safety-training", "week1", 5, "system", "system", "pending", True, "hr",
     "Hoàn thành đào tạo an toàn trên hệ thống",
     "Đây là mục do hệ thống ghi nhận; HR có thể xác nhận thủ công trong bản demo."),
    # Ba mục của luồng đào tạo (/me/training). `infection-training` cố ý dùng `upload`: đây là
    # mục trước đây lọt vào trang Thủ tục vì lọc theo `action_type`, nay nhóm việc giữ nó ở đúng
    # luồng học. Hai mục còn lại mang sẵn kết quả ôn tập để demo mức hội nhập không cần gọi LLM.
    ("safety-reading", "week1", 2, "check", "self", "done", True, "hr",
     "Đọc quy trình báo cáo sự cố y khoa",
     "Đọc bản hiện hành, sau đó làm bài ôn tập lấy câu hỏi từ chính tài liệu đó."),
    ("infection-training", "week1", 4, "upload", "approver", "pending", True, "mentor",
     "Hoàn thành tập huấn phòng ngừa nhiễm khuẩn",
     "Nộp biên bản hoặc giấy chứng nhận do đơn vị tập huấn cấp để người phụ trách xác nhận."),
    ("sop-quiz", "week1", 6, "check", "self", "waiting_approval", True, "mentor",
     "Tìm hiểu quy trình tiếp nhận người bệnh",
     "Mục đã hết lượt tự ôn trong bản demo; người phụ trách sẽ kèm và đánh giá trực tiếp."),
    ("practice-note", "week1", 7, "evidence", "approver", "pending", False, "mentor",
     "Nộp ghi chú thực hành tuần đầu",
     "Nộp ghi chú hoặc tệp mẫu để thử luồng minh chứng và xác nhận."),
    ("optional-tour", "week1", 7, "check", "self", "skipped", False, "mentor",
     "Tham gia buổi giới thiệu tự chọn",
     "Mục tự chọn đã được bỏ qua để minh họa trạng thái skipped."),
    ("first-review", "day30", 30, "evidence", "approver", "in_progress", True, "manager",
     "Nộp bản tổng kết 30 ngày",
     "Viết kết quả đã học, vướng mắc và việc cần hỗ trợ; quản lý xác nhận."),
    ("feedback", "day30", 30, "check", "self", "pending", False, "mentor",
     "Gửi phản hồi về trải nghiệm onboarding",
     "Trao đổi với mentor, sau đó tự tích hoàn thành mục tự chọn."),
    ("advanced-access", "day60", 60, "evidence", "approver", "blocked", False, "manager",
     "Đánh giá nhu cầu quyền nâng cao",
     "Mục đang vướng để thử trạng thái blocked; HR có thể yêu cầu bổ sung hoặc bỏ qua."),
    ("independent-work", "day60", 60, "check", "self", "pending", True, "mentor",
     "Tự thực hiện công việc theo phạm vi được giao",
     "Chỉ xác nhận khi mentor đã hướng dẫn và công việc nằm trong phạm vi được phép."),
    ("final-review", "day90", 90, "evidence", "approver", "pending", True, "manager",
     "Đánh giá cuối lộ trình 90 ngày",
     "Nộp bản tổng kết giả lập để quản lý và HR đối chiếu kết quả."),
    ("next-steps", "day90", 90, "check", "self", "pending", True, "manager",
     "Thống nhất mục tiêu giai đoạn tiếp theo",
     "Trao đổi cùng quản lý rồi tự xác nhận đã nhận hướng dẫn."),
)


def _quiz_result(seed: str, *, decision: str, score: int, attempts: int, feedback: str) -> dict:
    """Một lượt ôn tập đã chấm, đúng dạng `routes/employee.submit_learning_quiz` ghi lại."""
    return {"learning_quiz_attempts": attempts, "learning_quiz_result": {
        "quiz_id": str(uuid5(NAMESPACE, seed)), "decision": decision, "score": score, "total": 3,
        "attempts": attempts, "max_attempts": 3, "feedback": feedback, "review": [], "sources": [],
        "evaluated_at": f"{today_local().isoformat()}T09:00:00+00:00", "submitted_by": str(USER_ID),
    }}


async def create_people(session: AsyncSession) -> None:
    people = (
        (STAFF_ID, "Nhân viên Demo", "Người mới thử nghiệm", "Phòng Demo", EMAIL),
        (HR_STAFF_ID, "HR Demo", "Chuyên viên nhân sự", "Nhân sự", HR_EMAIL),
        (MANAGER_ID, "Quản lý Demo", "Quản lý trực tiếp", "Phòng Demo", "manager.demo@example.com"),
        (MENTOR_ID, "Mentor Demo", "Người hướng dẫn", "Phòng Demo", "mentor.demo@example.com"),
    )
    for staff_id, name, title, department, email in people:
        await session.execute(text("""
            INSERT INTO staff (id, full_name, title, department, email)
            VALUES (:id, :name, :title, :department, :email)
            ON CONFLICT DO NOTHING
        """), {"id": staff_id, "name": name, "title": title, "department": department, "email": email})
    password_hash, department_hash = await asyncio.gather(
        asyncio.to_thread(hash_password, PASSWORD),
        asyncio.to_thread(hash_password, DEPARTMENT_PASSWORD),
    )
    # Quản lý và mentor đã có trong `staff` từ trước nhưng chưa có đường đăng nhập, nên console
    # khoa (`routes/department.py`) không ai vào được. Cả hai mang role `approver`: phạm vi của
    # họ là khoa ghi trong hồ sơ staff, không phải một cột quyền riêng.
    for user_id, staff_id, email, role, secret in (
        (USER_ID, STAFF_ID, EMAIL, "employee", password_hash),
        (HR_USER_ID, HR_STAFF_ID, HR_EMAIL, "hr", password_hash),
        (MANAGER_USER_ID, MANAGER_ID, MANAGER_EMAIL, "approver", department_hash),
        (MENTOR_USER_ID, MENTOR_ID, MENTOR_EMAIL, "approver", department_hash),
    ):
        await session.execute(text("""
            INSERT INTO users (id, staff_id, email, password_hash, role)
            VALUES (:id, :staff_id, :email, :password_hash, :role)
            ON CONFLICT DO NOTHING
        """), {"id": user_id, "staff_id": staff_id, "email": email,
               "password_hash": secret, "role": role})
    await session.execute(text("""
        INSERT INTO employees (id, staff_id, position, department, branch, contract_type,
                               start_date, manager_staff_id, mentor_staff_id, status)
        VALUES (:id, :staff_id, 'Nhân viên Demo', 'Phòng Demo', 'DEMO', 'probation',
                :start_date, :manager_id, :mentor_id, 'preboarding')
        ON CONFLICT DO NOTHING
    """), {"id": EMPLOYEE_ID, "staff_id": STAFF_ID, "start_date": today_local(),
           "manager_id": MANAGER_ID, "mentor_id": MENTOR_ID})


async def create_plan(session: AsyncSession) -> None:
    active = (await session.execute(text("""
        SELECT id, generated_by FROM onboarding_plans
        WHERE employee_id=:employee_id AND status='active'
    """), {"employee_id": EMPLOYEE_ID})).mappings().one_or_none()
    if active and (active["id"] != PLAN_ID or active["generated_by"] != "demo-bypass"):
        raise RuntimeError("Tài khoản demo đã có lộ trình khác; không ghi đè dữ liệu hiện có")
    if not active:
        await session.execute(text("""
            INSERT INTO onboarding_plans (id, employee_id, status, generated_by)
            VALUES (:id, :employee_id, 'active', 'demo-bypass')
            ON CONFLICT DO NOTHING
        """), {"id": PLAN_ID, "employee_id": EMPLOYEE_ID})

    owners = {"hr": HR_STAFF_ID, "manager": MANAGER_ID, "mentor": MENTOR_ID}
    evidences = {
        "mentor-evidence": {"note": "Đã tham gia buổi hướng dẫn demo; chờ HR xác nhận.", "files": []},
        # Kết quả ôn tập có sẵn: trang Đào tạo và hồ sơ HR có số thật để đối chiếu mà không gọi LLM.
        "safety-reading": _quiz_result("quiz-safety", decision="passed", score=3, attempts=1,
                                       feedback="Đã nắm đủ 3 ý chính."),
        "sop-quiz": _quiz_result("quiz-sop", decision="manual_review", score=1, attempts=3,
                                 feedback="Đã hết lượt tự ôn. Công việc được chuyển cho người "
                                          "phụ trách hướng dẫn và đánh giá."),
    }
    for key, phase, offset, action, verifier, status, required, owner, title, guidance in ITEMS:
        evidence = evidences.get(key)
        rationale = {"reason": "Tình huống giả lập để thử luồng onboarding."}
        if key in ("practice-certificate", "university-diploma"):
            rationale["credential_document_type"] = (
                "LEGACY_KCB_CERTIFICATE" if key == "practice-certificate" else "HMU_UNIVERSITY_DIPLOMA"
            )
        await session.execute(text("""
            INSERT INTO plan_items (id, plan_id, source_key, origin, title, description, phase,
                                    due_at, owner_staff_id, verify_by, action_type, required,
                                    status, completed_at, completed_by, evidence, rationale)
            VALUES (:id, :plan_id, :source_key, 'hr', :title, :description, :phase,
                    :due_at, :owner_staff_id, :verify_by, :action_type, :required,
                    :status, :completed_at, :completed_by, CAST(:evidence AS jsonb),
                    CAST(:rationale AS jsonb))
            ON CONFLICT DO NOTHING
        """), {
            "id": uuid5(NAMESPACE, key), "plan_id": PLAN_ID, "source_key": f"demo-{key}",
            "title": title, "description": guidance, "phase": phase,
            "due_at": today_local() + timedelta(days=offset), "owner_staff_id": owners[owner],
            "verify_by": verifier, "action_type": action, "required": required,
            "status": status, "completed_at": today_local() if status == "done" else None,
            "completed_by": USER_ID if status == "done" else None,
            "evidence": json.dumps(evidence, ensure_ascii=False) if evidence else None,
            "rationale": json.dumps(rationale, ensure_ascii=False),
        })
    for key, document_type in (
        ("practice-certificate", "LEGACY_KCB_CERTIFICATE"),
        ("university-diploma", "HMU_UNIVERSITY_DIPLOMA"),
    ):
        guidance = next(item[9] for item in ITEMS if item[0] == key)
        await session.execute(text("""
            UPDATE plan_items
            SET description=:description,
                rationale=COALESCE(rationale, '{}'::jsonb) ||
                jsonb_build_object('credential_document_type', CAST(:document_type AS text))
            WHERE id=:id AND plan_id=:plan_id
        """), {"id": uuid5(NAMESPACE, key), "plan_id": PLAN_ID,
                 "document_type": document_type, "description": guidance})


async def create_workflow_examples(session: AsyncSession) -> None:
    await session.execute(text("""
        INSERT INTO approvals (id, employee_id, plan_item_id, kind, payload, sla_due_at)
        VALUES (:id, :employee_id, :item_id, 'system_access', CAST(:payload AS jsonb),
                now() + interval '4 hours')
        ON CONFLICT DO NOTHING
    """), {"id": uuid5(NAMESPACE, "approval"), "employee_id": EMPLOYEE_ID,
           "item_id": uuid5(NAMESPACE, "access-pending"),
           "payload": json.dumps({"system": "HIS DEMO", "permissions": "Xem dữ liệu mẫu",
                                  "reason": "Thử hàng đợi phê duyệt"}, ensure_ascii=False)})
    await session.execute(text("""
        INSERT INTO escalations (id, employee_id, question, status)
        VALUES (:id, :employee_id, :question, 'open')
        ON CONFLICT DO NOTHING
    """), {"id": uuid5(NAMESPACE, "escalation"), "employee_id": EMPLOYEE_ID,
           "question": "[DEMO] Tôi cần hỏi ai khi không vào được hệ thống mẫu?"})
    await session.execute(text("""
        INSERT INTO memory_notes (id, employee_id, kind, content)
        VALUES (:id, :employee_id, 'preference', :content)
        ON CONFLICT DO NOTHING
    """), {"id": uuid5(NAMESPACE, "memory"), "employee_id": EMPLOYEE_ID,
           "content": "Tình huống demo: ưu tiên hướng dẫn từng bước bằng tiếng Việt."})
    await session.execute(text("""
        INSERT INTO notices (id, title, body, priority, scope, author_staff_id, authority,
                             expires_at, confirmed_at)
        VALUES (:id, :title, :body, 'attention', CAST(:scope AS jsonb), :author_staff_id,
                'HR Demo', now() + interval '30 days', now())
        ON CONFLICT DO NOTHING
    """), {"id": uuid5(NAMESPACE, "notice"), "title": "[DEMO] Lịch hướng dẫn giả lập",
           "body": "Đây là thông báo mẫu chỉ dành cho Phòng Demo.",
           "scope": json.dumps({"department": ["Phòng Demo"]}), "author_staff_id": HR_STAFF_ID})


async def main() -> None:
    if get_settings().app_env != "development":
        raise SystemExit("Chỉ tạo dữ liệu demo khi APP_ENV=development")
    try:
        async with Session() as session:
            try:
                await create_people(session)
                await create_plan(session)
                await create_workflow_examples(session)
                await session.commit()
            except BaseException:
                await session.rollback()
                raise
    finally:
        await engine.dispose()
    print(f"Demo employee: {EMAIL} / {PASSWORD}")
    print(f"Demo HR: {HR_EMAIL} / {PASSWORD}")
    print(f"Employee ID: {EMPLOYEE_ID}")
    print(f"Plan: {len(ITEMS)} tasks across 6 phases; no LLM calls")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())

