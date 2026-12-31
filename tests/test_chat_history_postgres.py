"""Opt-in real PostgreSQL test cho lịch sử chat: quyết định của agent phải sống qua lần tải lại.

Chỉ đúng hoặc sai ở tầng SQL: `append_message` ghi `status`, `warning`, `contact_hr` cùng tin
nhắn, `list_history` đọc lại đủ, nên UI không phải suy cảnh báo ra từ nội dung câu trả lời.

Đặt P145_TEST_DATABASE_URL trỏ vào một database đã `alembic upgrade head`.
"""

import asyncio
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.repositories.chat import append_message, list_history

WARNING = "Lưu ý: thông tin trên do AI trả lời từ kiến thức chung."


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _seed(session, staff: UUID, employee: UUID) -> None:
    await session.execute(
        text("""
            INSERT INTO staff (id, full_name, title, department, email, phone)
            VALUES (:staff, 'Nguyễn Văn Mới', 'Điều dưỡng', 'Khoa Nội', :email, '0900000009')
        """),
        {"staff": staff, "email": f"chat-{staff.hex[:8]}@example.test"},
    )
    await session.execute(
        text("""
            INSERT INTO employees (id, staff_id, position, department, branch, contract_type, start_date)
            VALUES (:employee, :staff, 'Điều dưỡng', 'Khoa Nội', 'BX', 'probation', CURRENT_DATE)
        """),
        {"employee": employee, "staff": staff},
    )
    await session.commit()


async def _cleanup(session, staff: UUID, employee: UUID) -> None:
    await session.execute(text("DELETE FROM threads WHERE employee_id = :employee"), {"employee": employee})
    await session.execute(text("DELETE FROM employees WHERE id = :employee"), {"employee": employee})
    await session.execute(text("DELETE FROM staff WHERE id = :staff"), {"staff": staff})
    await session.commit()


def test_history_keeps_the_agent_verdict_for_each_message():
    engine, factory = _session_factory()
    staff, employee = uuid4(), uuid4()

    async def run():
        async with factory() as session:
            await _seed(session, staff, employee)
            try:
                await append_message(session, employee, "user", "Nghỉ phép ở chi nhánh Sao Hoả thế nào?")
                await append_message(
                    session, employee, "assistant", "Thường thì nghỉ phép theo quy định chung.",
                    status="general_knowledge", warning=WARNING, contact_hr=True,
                )
                rows = await list_history(session, employee)
            finally:
                await _cleanup(session, staff, employee)
        await engine.dispose()
        return rows

    rows = asyncio.run(run())
    answer, question = rows  # mới nhất trước
    assert (answer["status"], answer["warning"], answer["contact_hr"]) == ("general_knowledge", WARNING, True)
    # Câu hỏi của người dùng không mang quyết định nào, và `contact_hr` không được NULL.
    assert (question["status"], question["warning"], question["contact_hr"]) == (None, None, False)
