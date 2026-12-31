"""Console trưởng khoa chỉ thấy khoa mình — kiểm ở tầng SQL, nơi phạm vi thật sự được thực thi.

Đây là test viết TRƯỚC giao diện, vì nó là phần duy nhất của console trưởng khoa có thể gây hại
nếu sai. Mọi id ở `routes/department.py` đều đến từ URL: `employee_id`, `approval_id`. Nếu phạm
vi chỉ áp cho truy vấn DANH SÁCH mà không áp cho truy vấn CHI TIẾT, thì một trưởng khoa dán UUID
của khoa khác vào URL là đọc được cả hồ sơ — email đăng nhập, lần đăng nhập cuối, cả lộ trình.
IDOR kinh điển, và nó không báo lỗi gì.

Năm thứ phải giữ:
  - roster, readiness, hồ sơ, ảnh thẻ: khoa khác KHÔNG tồn tại (None/rỗng, không phải dữ liệu);
  - phiếu duyệt: chỉ phiếu của người trong khoa, và chỉ `kind` trong `DECIDABLE_KINDS`;
  - `decide_approval` phải trượt ngay trong câu UPDATE, không chỉ ở truy vấn đọc;
  - `policy_exception` không duyệt được dù phiếu đó thuộc đúng khoa mình;
  - HR (`department=None`) vẫn thấy hết — phạm vi là tuỳ chọn, không phải mặc định.

Đặt P145_TEST_DATABASE_URL trỏ vào một database đã `alembic upgrade head`. Mọi dòng tạo ở đây
mang id riêng của lần chạy và được xoá sau khi xong.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.api.routes.department import DECIDABLE_KINDS
from backend.repositories.employees import get_detail, get_photo, list_starting_on, list_summaries
from backend.repositories.hr import decide_approval, list_approvals

MINE = "Khoa Nội THỬ"
THEIRS = "Khoa Ngoại THỬ"


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


class Scenario:
    """Hai khoa, mỗi khoa một người mới. Khoa mình có ba phiếu, khoa kia có một."""

    def __init__(self) -> None:
        self.mine_staff, self.theirs_staff, self.boss_staff = uuid4(), uuid4(), uuid4()
        self.mine, self.theirs = uuid4(), uuid4()
        self.boss_user = uuid4()
        self.access, self.exception, self.plan_change, self.their_access = uuid4(), uuid4(), uuid4(), uuid4()
        self.tag = uuid4().hex[:8]

    async def seed(self, session) -> None:
        await session.execute(
            text("""
                INSERT INTO staff (id, full_name, title, department, email) VALUES
                  (:mine,'Người Khoa Nội','Điều dưỡng',:d_mine,:e1),
                  (:theirs,'Người Khoa Ngoại','Điều dưỡng',:d_theirs,:e2),
                  (:boss,'Trưởng Khoa Nội','Trưởng khoa',:d_mine,:e3)
            """),
            {"mine": self.mine_staff, "theirs": self.theirs_staff, "boss": self.boss_staff,
             "d_mine": MINE, "d_theirs": THEIRS, "e1": f"a-{self.tag}@bx.example",
             "e2": f"b-{self.tag}@bx.example", "e3": f"c-{self.tag}@bx.example"},
        )
        # Trưởng khoa dùng chính role `approver`: phạm vi lấy từ `staff.department` của họ.
        await session.execute(
            text("INSERT INTO users (id, staff_id, email, password_hash, role) "
                 "VALUES (:id,:staff,:email,'x','approver')"),
            {"id": self.boss_user, "staff": self.boss_staff, "email": f"c-{self.tag}@bx.example"},
        )
        await session.execute(
            text("""
                INSERT INTO employees (id,staff_id,position,department,branch,contract_type,start_date,
                                       shift,status)
                VALUES (:mine,:mine_staff,'Điều dưỡng',:d_mine,'HCM','probation',CURRENT_DATE,'office','active'),
                       (:theirs,:theirs_staff,'Điều dưỡng',:d_theirs,'HCM','probation',CURRENT_DATE,'office','active')
            """),
            {"mine": self.mine, "mine_staff": self.mine_staff, "theirs": self.theirs,
             "theirs_staff": self.theirs_staff, "d_mine": MINE, "d_theirs": THEIRS},
        )
        await session.execute(text("UPDATE employees SET photo = :photo WHERE id = ANY(:ids)"),
                              {"photo": b"fake-jpeg", "ids": [self.mine, self.theirs]})
        sla = datetime.now(UTC) + timedelta(days=1)
        await session.execute(
            text("""
                INSERT INTO approvals (id,employee_id,kind,payload,sla_due_at,status) VALUES
                  (:access,:mine,'system_access',CAST('{}' AS jsonb),:sla,'pending'),
                  (:exception,:mine,'policy_exception',CAST('{}' AS jsonb),:sla,'pending'),
                  (:plan,:mine,'plan_change',CAST('{}' AS jsonb),:sla,'pending'),
                  (:their,:theirs,'system_access',CAST('{}' AS jsonb),:sla,'pending')
            """),
            {"access": self.access, "exception": self.exception, "plan": self.plan_change,
             "their": self.their_access, "mine": self.mine, "theirs": self.theirs, "sla": sla},
        )
        await session.commit()

    async def cleanup(self, session) -> None:
        ids = [self.access, self.exception, self.plan_change, self.their_access]
        await session.execute(text("DELETE FROM audit_log WHERE target_id = ANY(:ids)"),
                              {"ids": [str(entry) for entry in ids]})
        await session.execute(text("DELETE FROM approvals WHERE id = ANY(:ids)"), {"ids": ids})
        await session.execute(text("DELETE FROM employees WHERE id = ANY(:ids)"),
                              {"ids": [self.mine, self.theirs]})
        await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": self.boss_user})
        await session.execute(text("DELETE FROM staff WHERE id = ANY(:ids)"),
                              {"ids": [self.mine_staff, self.theirs_staff, self.boss_staff]})
        await session.commit()


def _run(body) -> None:
    engine, factory = _session_factory()
    scenario = Scenario()

    async def main():
        async with factory() as session:
            await scenario.seed(session)
        try:
            async with factory() as session:
                await body(session, scenario)
        finally:
            async with factory() as session:
                await scenario.cleanup(session)
            await engine.dispose()

    asyncio.run(main())


def test_other_departments_employee_does_not_exist():
    """Chỗ dễ hở nhất: id đến từ URL, nên phải lọc ở truy vấn CHI TIẾT, không chỉ ở danh sách."""
    async def body(session, scenario: Scenario):
        assert await get_detail(session, scenario.mine, department=MINE) is not None
        assert await get_detail(session, scenario.theirs, department=MINE) is None, \
            "dán UUID khoa khác vào URL không được ra hồ sơ"
        # HR không truyền phạm vi thì vẫn thấy cả hai.
        assert await get_detail(session, scenario.theirs) is not None

    _run(body)


def test_photo_follows_the_same_scope_as_the_record():
    async def body(session, scenario: Scenario):
        assert await get_photo(session, scenario.mine, department=MINE) == b"fake-jpeg"
        with pytest.raises(Exception):  # NotFoundError: ảnh thẻ cũng là hồ sơ cá nhân
            await get_photo(session, scenario.theirs, department=MINE)

    _run(body)


def test_roster_and_readiness_stop_at_the_department_line():
    async def body(session, scenario: Scenario):
        mine = await list_summaries(session, department=MINE)
        assert {row["id"] for row in mine} == {scenario.mine}

        starting = await list_starting_on(session, datetime.now(UTC).date(), department=MINE)
        assert scenario.theirs not in {row["id"] for row in starting}

        # Lọc theo khoa là TUỲ CHỌN: HR vẫn thấy cả hai người.
        everyone = {row["id"] for row in await list_summaries(session)}
        assert {scenario.mine, scenario.theirs} <= everyone

    _run(body)


def test_approvals_are_filtered_by_department_and_kind():
    async def body(session, scenario: Scenario):
        visible = await list_approvals(session, "pending", department=MINE, kinds=DECIDABLE_KINDS)
        ids = {row["id"] for row in visible}
        assert scenario.access in ids and scenario.plan_change in ids
        assert scenario.exception not in ids, "ngoại lệ chính sách là việc của HR"
        assert scenario.their_access not in ids, "phiếu khoa khác không được hiện"

    _run(body)


def test_deciding_another_departments_approval_changes_nothing():
    """Lọc ở truy vấn đọc là chưa đủ: `approval_id` đến từ URL nên câu UPDATE phải tự trượt."""
    async def body(session, scenario: Scenario):
        assert await decide_approval(
            session, approval_id=scenario.their_access, status="approved", reason=None,
            actor_user_id=scenario.boss_user, department=MINE, kinds=DECIDABLE_KINDS,
        ) is None
        still_pending = (await session.execute(
            text("SELECT status FROM approvals WHERE id = :id"), {"id": scenario.their_access}
        )).scalar_one()
        assert still_pending == "pending", "phiếu khoa khác phải nguyên vẹn"

    _run(body)


def test_policy_exception_cannot_be_decided_even_inside_the_department():
    async def body(session, scenario: Scenario):
        assert await decide_approval(
            session, approval_id=scenario.exception, status="approved", reason=None,
            actor_user_id=scenario.boss_user, department=MINE, kinds=DECIDABLE_KINDS,
        ) is None
        assert (await session.execute(
            text("SELECT status FROM approvals WHERE id = :id"), {"id": scenario.exception}
        )).scalar_one() == "pending"

    _run(body)


def test_deciding_an_approval_in_the_department_works():
    """Phạm vi phải chặn đúng chỗ cần chặn, không chặn luôn việc hợp lệ."""
    async def body(session, scenario: Scenario):
        decided = await decide_approval(
            session, approval_id=scenario.access, status="approved", reason=None,
            actor_user_id=scenario.boss_user, department=MINE, kinds=DECIDABLE_KINDS,
        )
        assert decided is not None and decided["status"] == "approved"
        # Người quyết được ghi lại: trưởng khoa ký thì phải biết là ai ký.
        approver = (await session.execute(
            text("SELECT approver_staff_id FROM approvals WHERE id = :id"), {"id": scenario.access}
        )).scalar_one()
        assert approver == scenario.boss_staff

    _run(body)
