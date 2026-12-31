"""HR vô hiệu hoá tài khoản đăng nhập của một người mới.

Bốn thứ chỉ đúng hoặc sai ở tầng SQL, không test được bằng session giả:
  - chỉ chạm tài khoản `role='employee'` của đúng người, không chạm người bên cạnh hay HR;
  - sau khi vô hiệu hoá thì `get_user_by_email` không trả tài khoản đó nữa (đường đăng nhập);
  - gọi lần hai trả None — `WHERE u.is_active` làm việc này idempotent, không ghi hai dòng audit;
  - hồ sơ, lộ trình và dấu vết `plan_items.completed_by` vẫn còn (không `DELETE FROM users`).

Đặt P145_TEST_DATABASE_URL trỏ vào một database đã `alembic upgrade head`. Mọi dòng tạo ở đây
mang id riêng của lần chạy và được xoá sau khi xong.
"""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.repositories.hr import deactivate_employee_account
from backend.repositories.users import get_user_by_email


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


class Scenario:
    """Hai người mới cùng khoa và một HR, mỗi người một tài khoản đang hoạt động."""

    def __init__(self) -> None:
        self.staff, self.other_staff, self.hr_staff = uuid4(), uuid4(), uuid4()
        self.employee, self.other_employee = uuid4(), uuid4()
        self.user, self.other_user, self.hr_user = uuid4(), uuid4(), uuid4()
        self.plan, self.item = uuid4(), uuid4()
        self.tag = uuid4().hex[:8]

    def email(self, who: str) -> str:
        return f"{who}-{self.tag}@bx.example"

    async def seed(self, session) -> None:
        await session.execute(
            text("""
                INSERT INTO staff (id, full_name, title, department, email) VALUES
                  (:staff,'Nguyễn Văn Nam','Điều dưỡng','Khoa Nội',:nam),
                  (:other,'Người Bên Cạnh','Điều dưỡng','Khoa Nội',:other_email),
                  (:hr_staff,'Phụ Trách Nhân Sự','Chuyên viên','Phòng NS',:hr_email)
            """),
            {"staff": self.staff, "other": self.other_staff, "hr_staff": self.hr_staff,
             "nam": self.email("nam"), "other_email": self.email("khac"), "hr_email": self.email("hr")},
        )
        await session.execute(
            text("""
                INSERT INTO users (id, staff_id, email, password_hash, role) VALUES
                  (:user,:staff,:nam,'x','employee'),
                  (:other_user,:other,:other_email,'x','employee'),
                  (:hr_user,:hr_staff,:hr_email,'x','hr')
            """),
            {"user": self.user, "staff": self.staff, "other_user": self.other_user,
             "other": self.other_staff, "hr_user": self.hr_user, "hr_staff": self.hr_staff,
             "nam": self.email("nam"), "other_email": self.email("khac"), "hr_email": self.email("hr")},
        )
        await session.execute(
            text("""
                INSERT INTO employees (id,staff_id,position,department,branch,contract_type,start_date,
                                       shift,status)
                VALUES (:id,:staff,'Điều dưỡng','Khoa Nội','HCM','probation',CURRENT_DATE,'office','active'),
                       (:other_id,:other,'Điều dưỡng','Khoa Nội','HCM','probation',CURRENT_DATE,'office',
                        'active')
            """),
            {"id": self.employee, "staff": self.staff,
             "other_id": self.other_employee, "other": self.other_staff},
        )
        await session.execute(
            text("INSERT INTO onboarding_plans (id,employee_id,revision,status) VALUES (:id,:e,1,'active')"),
            {"id": self.plan, "e": self.employee},
        )
        # `completed_by` trỏ vào tài khoản sắp bị vô hiệu hoá: đây là khoá ngoại NO ACTION khiến
        # `DELETE FROM users` không chạy được, và là dấu vết phải còn sau khi vô hiệu hoá.
        await session.execute(
            text("""
                INSERT INTO plan_items (id,plan_id,origin,title,description,phase,verify_by,action_type,
                                        required,status,completed_at,completed_by)
                VALUES (:id,:plan,'hr','Đã xong rồi','','day1','self','check',true,'done',now(),:user)
            """),
            {"id": self.item, "plan": self.plan, "user": self.user},
        )
        await session.commit()

    async def cleanup(self, session) -> None:
        await session.execute(
            text("DELETE FROM audit_log WHERE target_id = ANY(:ids)"),
            {"ids": [str(self.employee), str(self.other_employee)]},
        )
        await session.execute(text("DELETE FROM plan_items WHERE plan_id = :p"), {"p": self.plan})
        await session.execute(text("DELETE FROM onboarding_plans WHERE id = :p"), {"p": self.plan})
        await session.execute(
            text("DELETE FROM employees WHERE id = ANY(:ids)"),
            {"ids": [self.employee, self.other_employee]},
        )
        await session.execute(
            text("DELETE FROM users WHERE id = ANY(:ids)"),
            {"ids": [self.user, self.other_user, self.hr_user]},
        )
        await session.execute(
            text("DELETE FROM staff WHERE id = ANY(:ids)"),
            {"ids": [self.staff, self.other_staff, self.hr_staff]},
        )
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


async def _active(session, user_id) -> bool:
    return bool((await session.execute(
        text("SELECT is_active FROM users WHERE id = :id"), {"id": user_id}
    )).scalar_one())


def test_deactivation_hits_only_that_employee_and_blocks_login():
    async def body(session, scenario: Scenario):
        row = await deactivate_employee_account(
            session, employee_id=scenario.employee, actor_user_id=scenario.hr_user, reason="Đã nghỉ việc",
        )
        assert row is not None and row["login_email"] == scenario.email("nam")

        assert await _active(session, scenario.user) is False
        # Người bên cạnh cùng khoa và tài khoản HR không bị kéo theo.
        assert await _active(session, scenario.other_user) is True
        assert await _active(session, scenario.hr_user) is True

        # Đường đăng nhập đóng lại: `get_user_by_email` lọc `is_active`.
        assert await get_user_by_email(session, scenario.email("nam")) is None
        assert await get_user_by_email(session, scenario.email("khac")) is not None

        trace = (await session.execute(
            text("""
                SELECT payload->>'reason' AS reason FROM audit_log
                WHERE action = 'employee_account_deactivated' AND target_id = :target
            """),
            {"target": str(scenario.employee)},
        )).mappings().all()
        assert [entry["reason"] for entry in trace] == ["Đã nghỉ việc"]

    _run(body)


def test_second_call_is_a_no_op_and_record_survives():
    async def body(session, scenario: Scenario):
        await deactivate_employee_account(
            session, employee_id=scenario.employee, actor_user_id=scenario.hr_user, reason="Đã nghỉ việc",
        )
        again = await deactivate_employee_account(
            session, employee_id=scenario.employee, actor_user_id=scenario.hr_user, reason="Bấm lại",
        )
        assert again is None  # `WHERE u.is_active` chặn, nên không ghi dòng audit thứ hai
        count = (await session.execute(
            text("""
                SELECT count(*) FROM audit_log
                WHERE action = 'employee_account_deactivated' AND target_id = :target
            """),
            {"target": str(scenario.employee)},
        )).scalar_one()
        assert count == 1

        # Hồ sơ và dấu vết ai đã làm việc gì vẫn còn: tài khoản bị khoá, không bị xoá.
        assert (await session.execute(
            text("SELECT count(*) FROM employees WHERE id = :id"), {"id": scenario.employee}
        )).scalar_one() == 1
        assert (await session.execute(
            text("SELECT completed_by FROM plan_items WHERE id = :id"), {"id": scenario.item}
        )).scalar_one() == scenario.user

    _run(body)


def test_unknown_employee_returns_none():
    async def body(session, scenario: Scenario):
        assert await deactivate_employee_account(
            session, employee_id=uuid4(), actor_user_id=scenario.hr_user, reason="Không có ai",
        ) is None

    _run(body)
