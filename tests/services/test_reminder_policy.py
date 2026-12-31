from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from backend.services.notifications.reminders import (
    compose_reminder_message,
    is_in_working_hours,
    process_due_reminders,
    reconcile_plan_item_reminders,
)


def test_shift_working_hours_office():
    tz = ZoneInfo("Asia/Ho_Chi_Minh")

    # Thứ Hai 10:00 (trong giờ hành chính)
    dt_office_in = datetime(2026, 10, 5, 10, 0, tzinfo=tz)
    assert is_in_working_hours("office", dt_office_in) is True

    # Thứ Hai 18:30 (ngoài giờ hành chính)
    dt_office_out = datetime(2026, 10, 5, 18, 30, tzinfo=tz)
    assert is_in_working_hours("office", dt_office_out) is False

    # Thứ Hai 07:00 (chưa đến giờ làm)
    dt_office_early = datetime(2026, 10, 5, 7, 0, tzinfo=tz)
    assert is_in_working_hours("office", dt_office_early) is False

    # Chủ Nhật 10:00 (ngày nghỉ cuối tuần)
    dt_sunday = datetime(2026, 10, 4, 10, 0, tzinfo=tz)
    assert is_in_working_hours("office", dt_sunday) is False


def test_shift_working_hours_night():
    tz = ZoneInfo("Asia/Ho_Chi_Minh")

    # 22:00 đêm (trong ca đêm)
    dt_night_in = datetime(2026, 10, 5, 22, 0, tzinfo=tz)
    assert is_in_working_hours("night", dt_night_in) is True

    # 03:00 sáng (trong ca đêm)
    dt_night_early = datetime(2026, 10, 6, 3, 0, tzinfo=tz)
    assert is_in_working_hours("night", dt_night_early) is True

    # 14:00 chiều (ngoài ca đêm)
    dt_night_out = datetime(2026, 10, 5, 14, 0, tzinfo=tz)
    assert is_in_working_hours("night", dt_night_out) is False


def test_shift_working_hours_rotating():
    tz = ZoneInfo("Asia/Ho_Chi_Minh")

    # 15:00 chiều (trong khung 7:00 - 21:00)
    dt_rot_in = datetime(2026, 10, 5, 15, 0, tzinfo=tz)
    assert is_in_working_hours("rotating", dt_rot_in) is True

    # 22:30 đêm (quá 21:00)
    dt_rot_out = datetime(2026, 10, 5, 22, 30, tzinfo=tz)
    assert is_in_working_hours("rotating", dt_rot_out) is False


def test_compose_reminder_messages_escalation():
    name = "Nguyễn Văn A"
    task = "Nộp chứng chỉ hành nghề"
    due = "10/10/2026"

    msg1 = compose_reminder_message("due_soon", 1, name, task, due)
    assert name in msg1
    assert task in msg1
    assert "sắp đến hạn" in msg1

    msg2 = compose_reminder_message("due_soon", 2, name, task, due)
    assert "hạn chót" in msg2

    msg3 = compose_reminder_message("overdue", 3, name, task, due)
    assert "quá hạn hơn 24 giờ" in msg3
    assert "Buddy đã ghi nhận và thông báo tới bộ phận phụ trách" in msg3


@pytest.mark.asyncio
async def test_reconcile_plan_item_reminders():
    session = AsyncMock()
    now = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)

    await reconcile_plan_item_reminders(session, now=now)

    assert session.execute.await_count == 2
    insert_sql = str(session.execute.await_args_list[1].args[0])
    assert "ON CONFLICT (plan_item_id, attempt)" in insert_sql
    assert "pi.due_at + stage.delta" in insert_sql
    assert session.execute.await_args_list[1].args[1] == {"now": now}


class MockMappingsResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows


@pytest.mark.asyncio
async def test_process_due_reminders_cancelled_if_task_done():
    rem_id = uuid4()
    row = {
        "id": rem_id,
        "employee_id": uuid4(),
        "plan_item_id": uuid4(),
        "kind": "due_soon",
        "attempt": 1,
        "status": "scheduled",
        "employee_name": "Nguyễn Văn B",
        "shift": "office",
        "item_title": "Hoàn thành bài test",
        "item_status": "done",
        "due_at": datetime(2026, 10, 5, 10, 0, tzinfo=UTC),
        "topic_key": "training",
        "thread_id": uuid4(),
        "plan_status": "active",
        "employee_status": "active",
    }

    session = AsyncMock()
    session.execute.return_value = MockMappingsResult([row])

    stats = await process_due_reminders(session, now=datetime(2026, 10, 5, 10, 0, tzinfo=UTC))
    assert stats["cancelled"] == 1
    assert stats["sent"] == 0
    assert stats["held"] == 0
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_process_due_reminders_anti_spam_no_fourth_attempt():
    rem_id = uuid4()
    row = {
        "id": rem_id,
        "employee_id": uuid4(),
        "plan_item_id": uuid4(),
        "kind": "overdue",
        "attempt": 4,  # Quá 3 lần
        "status": "scheduled",
        "employee_name": "Trần Thị C",
        "shift": "office",
        "item_title": "Đăng ký vân tay",
        "item_status": "pending",
        "due_at": datetime(2026, 10, 5, 10, 0, tzinfo=UTC),
        "topic_key": "security",
        "thread_id": uuid4(),
        "plan_status": "active",
        "employee_status": "active",
    }

    session = AsyncMock()
    session.execute.return_value = MockMappingsResult([row])

    stats = await process_due_reminders(session, now=datetime(2026, 10, 5, 10, 0, tzinfo=UTC))
    assert stats["cancelled"] == 1
    assert stats["sent"] == 0


@pytest.mark.asyncio
async def test_process_due_reminders_held_outside_shift():
    rem_id = uuid4()
    tz = ZoneInfo("Asia/Ho_Chi_Minh")
    # 20:00 tối là ngoài giờ hành chính cho ca 'office'
    outside_time = datetime(2026, 10, 5, 20, 0, tzinfo=tz)

    row = {
        "id": rem_id,
        "employee_id": uuid4(),
        "plan_item_id": uuid4(),
        "kind": "due_soon",
        "attempt": 2,
        "status": "scheduled",
        "employee_name": "Lê Văn D",
        "shift": "office",
        "item_title": "Kiểm tra sức khỏe",
        "item_status": "pending",
        "due_at": outside_time,
        "topic_key": "health",
        "thread_id": uuid4(),
        "plan_status": "active",
        "employee_status": "active",
    }

    session = AsyncMock()
    session.execute.return_value = MockMappingsResult([row])

    stats = await process_due_reminders(session, now=outside_time)
    assert stats["held"] == 1
    assert stats["sent"] == 0


@pytest.mark.asyncio
async def test_process_due_reminders_skips_missed_early_attempt():
    now = datetime(2026, 10, 7, 10, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
    row = {
        "id": uuid4(),
        "employee_id": uuid4(),
        "plan_item_id": uuid4(),
        "kind": "due_soon",
        "attempt": 1,
        "status": "scheduled",
        "employee_name": "Nguyễn Văn A",
        "shift": "office",
        "item_title": "Nộp hồ sơ",
        "item_status": "pending",
        "due_at": datetime(2026, 10, 6, 10, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
        "topic_key": "training",
        "thread_id": uuid4(),
        "plan_status": "active",
        "employee_status": "active",
    }
    session = AsyncMock()
    session.execute.return_value = MockMappingsResult([row])

    stats = await process_due_reminders(session, now=now)

    assert stats["cancelled"] == 1
    assert stats["sent"] == 0


@pytest.mark.asyncio
async def test_process_due_reminders_attempt_3_escalates_to_hr():
    rem_id = uuid4()
    tz = ZoneInfo("Asia/Ho_Chi_Minh")
    work_time = datetime(2026, 10, 5, 10, 0, tzinfo=tz)

    row = {
        "id": rem_id,
        "employee_id": uuid4(),
        "plan_item_id": uuid4(),
        "kind": "overdue",
        "attempt": 3,
        "status": "scheduled",
        "employee_name": "Phạm Văn E",
        "shift": "office",
        "item_title": "Nộp hợp đồng lao động",
        "item_status": "pending",
        "due_at": work_time,
        "topic_key": "hr_policy",
        "thread_id": uuid4(),
        "plan_status": "active",
        "employee_status": "active",
    }

    session = AsyncMock()
    session.execute.return_value = MockMappingsResult([row])

    stats = await process_due_reminders(session, now=work_time)
    assert stats["sent"] == 1
    assert stats["escalated"] == 1
    session.commit.assert_awaited_once()
