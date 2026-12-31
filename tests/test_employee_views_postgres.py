"""Opt-in real PostgreSQL test cho các truy vấn phía nhân viên mà FE đọc trực tiếp.

Bốn thứ chỉ đúng hoặc sai ở tầng SQL, không test được bằng session giả:
  - `list_checklist` gắn tên người phụ trách, cờ quá hạn và lý do cá nhân hoá vào từng mục
  - `list_contacts` gộp một người giữ nhiều vai thành một dòng, giữ vai gần người mới nhất
  - `submit_item_evidence` chỉ chuyển mục đang mở, và KHÔNG tự đóng mục
  - `list_access_requests` chỉ trả phiếu của đúng người đang đăng nhập

Đặt P145_TEST_DATABASE_URL trỏ vào một database đã `alembic upgrade head`. Mọi dòng tạo ở đây
mang id riêng của lần chạy và được xoá sau khi xong.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.repositories.onboarding import (
    get_checklist_item,
    list_access_requests,
    list_checklist,
    list_contacts,
    submit_item_evidence,
)


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


class Scenario:
    """Một người mới, một lộ trình đang chạy, hai mục việc, một phiếu chờ duyệt."""

    def __init__(self) -> None:
        self.staff = uuid4()
        self.boss = uuid4()       # vừa là quản lý, vừa là mentor, vừa phụ trách chủ đề
        self.employee = uuid4()
        self.other_employee = uuid4()
        self.other_staff = uuid4()
        self.plan = uuid4()
        self.overdue_item = uuid4()
        self.evidence_item = uuid4()
        self.done_item = uuid4()
        self.topic = f"test-topic-{uuid4().hex[:8]}"
        self.approval = uuid4()
        self.other_approval = uuid4()

    async def seed(self, session) -> None:
        await session.execute(
            text("""
                INSERT INTO staff (id, full_name, title, department, email, phone) VALUES
                  (:boss, 'Trần Thị Quản Lý', 'Trưởng khoa', 'Khoa Nội', :boss_email, '0900000001'),
                  (:staff, 'Nguyễn Văn Nam', 'Điều dưỡng', 'Khoa Nội', :staff_email, NULL),
                  (:other, 'Người Khác', 'Điều dưỡng', 'Khoa Nội', :other_email, NULL)
            """),
            {"boss": self.boss, "staff": self.staff, "other": self.other_staff,
             "boss_email": f"boss-{self.boss.hex[:8]}@bx.example",
             "staff_email": f"nam-{self.staff.hex[:8]}@bx.example",
             "other_email": f"khac-{self.other_staff.hex[:8]}@bx.example"},
        )
        # Người phụ trách chủ đề cũng là quản lý: danh bạ phải gộp, không hiện hai dòng.
        await session.execute(
            text("INSERT INTO topics (key, name, owner_staff_id) VALUES (:k, 'Test', :boss)"),
            {"k": self.topic, "boss": self.boss},
        )
        await session.execute(
            text("""
                INSERT INTO employees (id,staff_id,position,department,branch,contract_type,start_date,
                                       shift,status,manager_staff_id,mentor_staff_id)
                VALUES (:id,:staff,'Điều dưỡng','Khoa Nội','HCM','probation',CURRENT_DATE,'office','active',
                        :boss,:boss),
                       (:other_id,:other_staff,'Điều dưỡng','Khoa Nội','HCM','probation',CURRENT_DATE,
                        'office','active',NULL,NULL)
            """),
            {"id": self.employee, "staff": self.staff, "boss": self.boss,
             "other_id": self.other_employee, "other_staff": self.other_staff},
        )
        await session.execute(
            text("""
                INSERT INTO onboarding_plans (id, employee_id, revision, status)
                VALUES (:id, :employee, 1, 'active')
            """),
            {"id": self.plan, "employee": self.employee},
        )
        await session.execute(
            text("""
                INSERT INTO plan_items (id,plan_id,source_key,origin,title,description,phase,due_at,
                                        owner_staff_id,verify_by,action_type,required,status,
                                        completed_at,rationale)
                VALUES
                  (:overdue,:plan,'health-check','requirement','Khám sức khoẻ','Nộp giấy khám','preboarding',
                   now() - interval '2 days',:boss,'approver','check',true,'pending',NULL,NULL),
                  (:evidence,:plan,NULL,'agent','Nộp chứng chỉ','Tải ảnh chứng chỉ','week1',
                   now() + interval '3 days',NULL,'self','upload',false,'pending',NULL,
                   CAST(:rationale AS jsonb)),
                  -- completed_at đặt ngay trong INSERT: done_needs_timestamp chặn ở chính câu lệnh này.
                  (:done,:plan,NULL,'hr','Đã xong rồi','', 'day1',
                   now() - interval '1 day',NULL,'self','check',true,'done',now(),NULL)
            """),
            {"overdue": self.overdue_item, "evidence": self.evidence_item, "done": self.done_item,
             "plan": self.plan, "boss": self.boss,
             "rationale": '{"reason": "CV cho thấy đã có chứng chỉ", "cv_quote": "Chứng chỉ ABC, 2024"}'},
        )
        await session.execute(
            text("""
                INSERT INTO approvals (id, employee_id, kind, payload, sla_due_at, status) VALUES
                  (:id,:employee,'system_access',CAST(:payload AS jsonb),:sla,'pending'),
                  (:other_id,:other_employee,'system_access',CAST(:payload AS jsonb),:sla,'pending')
            """),
            {"id": self.approval, "employee": self.employee, "other_id": self.other_approval,
             "other_employee": self.other_employee, "payload": '{"system": "HIS", "level": "read"}',
             "sla": datetime.now(UTC) + timedelta(days=1)},
        )
        await session.commit()

    async def cleanup(self, session) -> None:
        await session.execute(
            text("DELETE FROM approvals WHERE id = ANY(:ids)"),
            {"ids": [self.approval, self.other_approval]},
        )
        await session.execute(text("DELETE FROM plan_items WHERE plan_id = :plan"), {"plan": self.plan})
        await session.execute(text("DELETE FROM onboarding_plans WHERE id = :id"), {"id": self.plan})
        await session.execute(
            text("DELETE FROM employees WHERE id = ANY(:ids)"),
            {"ids": [self.employee, self.other_employee]},
        )
        await session.execute(text("DELETE FROM topics WHERE key = :k"), {"k": self.topic})
        await session.execute(
            text("DELETE FROM staff WHERE id = ANY(:ids)"),
            {"ids": [self.staff, self.boss, self.other_staff]},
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


def test_checklist_carries_owner_overdue_and_rationale():
    async def body(session, scenario: Scenario):
        rows = {row["id"]: row for row in await list_checklist(session, scenario.employee)}
        assert set(rows) == {scenario.overdue_item, scenario.evidence_item, scenario.done_item}

        overdue = rows[scenario.overdue_item]
        assert overdue["owner_name"] == "Trần Thị Quản Lý" and overdue["owner_title"] == "Trưởng khoa"
        assert overdue["overdue"] is True and overdue["required"] is True
        # ISO 8601 có chữ T, không phải dạng Postgres mà Safari không parse được.
        assert "T" in overdue["due_at"]

        personalised = rows[scenario.evidence_item]
        assert personalised["owner_name"] is None  # chưa gán người phụ trách
        assert personalised["overdue"] is False
        assert personalised["rationale"]["cv_quote"] == "Chứng chỉ ABC, 2024"

        # Quá hạn tính theo trạng thái: mục đã xong thì không bao giờ là quá hạn.
        assert rows[scenario.done_item]["overdue"] is False

    _run(body)


def test_contacts_merge_one_person_holding_several_roles():
    async def body(session, scenario: Scenario):
        rows = await list_contacts(session, scenario.employee)
        boss = [row for row in rows if row["id"] == scenario.boss]
        assert len(boss) == 1, "một người giữ ba vai vẫn chỉ là một dòng trong danh bạ"
        assert boss[0]["kind"] == "manager", "giữ vai gần người mới nhất"
        assert boss[0]["phone"] == "0900000001"
        # Người mới không phải là người liên hệ của chính mình.
        assert scenario.staff not in {row["id"] for row in rows}

    _run(body)


def test_evidence_moves_item_to_waiting_without_closing_it():
    async def body(session, scenario: Scenario):
        evidence = {"note": "Đã nộp bản chụp", "files": [{"name": "cc.pdf", "size": 1024}]}
        updated = await submit_item_evidence(session, scenario.employee, scenario.evidence_item, evidence)
        assert updated is not None
        assert updated["status"] == "waiting_approval", "nộp minh chứng không đóng mục"
        assert updated["evidence"]["files"][0]["name"] == "cc.pdf"

        # Mục đã chốt không nhận thêm minh chứng, và không bị mở lại.
        assert await submit_item_evidence(session, scenario.employee, scenario.done_item, evidence) is None
        still_done = await get_checklist_item(session, scenario.employee, scenario.done_item)
        assert still_done["status"] == "done"

        # Mục của người khác không tồn tại đối với người này.
        foreign = await submit_item_evidence(session, scenario.other_employee, scenario.evidence_item, evidence)
        assert foreign is None

    _run(body)


def test_access_requests_are_scoped_to_the_signed_in_employee():
    async def body(session, scenario: Scenario):
        rows = await list_access_requests(session, scenario.employee)
        assert [row["id"] for row in rows] == [scenario.approval]
        assert rows[0]["payload"]["system"] == "HIS"
        assert rows[0]["approver_name"] is None and rows[0]["decided_at"] is None
        assert "T" in rows[0]["requested_at"]

    _run(body)


def test_item_lookup_refuses_a_foreign_id():
    async def body(session, scenario: Scenario):
        assert await get_checklist_item(session, scenario.employee, scenario.evidence_item) is not None
        assert await get_checklist_item(session, scenario.other_employee, scenario.evidence_item) is None
        assert await get_checklist_item(session, scenario.employee, UUID(int=0)) is None

    _run(body)
