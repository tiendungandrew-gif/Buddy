from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.services.plans.risks import calculate_onboarding_risk, scan_at_risk_employees


def test_calculate_risk_early_stage_not_at_risk():
    # Mới qua 25% thời gian (15/60 ngày), dù chưa làm task nào cũng chưa báo nguy cơ
    res = calculate_onboarding_risk(
        days_elapsed=15,
        total_days=60,
        completed_tasks=0,
        total_tasks=10,
    )
    assert res["at_risk"] is False
    assert res["time_ratio"] == 0.25
    assert res["completion_ratio"] == 0.0
    assert res["risk_level"] == "low"


def test_calculate_risk_on_track_not_at_risk():
    # Qua 60% thời gian (36/60 ngày), hoàn thành 50% task (5/10 task >= 25%) -> Không nguy cơ
    res = calculate_onboarding_risk(
        days_elapsed=36,
        total_days=60,
        completed_tasks=5,
        total_tasks=10,
    )
    assert res["at_risk"] is False
    assert res["time_ratio"] == 0.6
    assert res["completion_ratio"] == 0.5
    assert res["risk_level"] == "low"


def test_calculate_risk_delayed_at_risk_medium():
    # Đã qua đúng 50% thời gian (30/60 ngày), nhưng mới hoàn thành 20% task (2/10 < 25%) -> Cảnh báo
    res = calculate_onboarding_risk(
        days_elapsed=30,
        total_days=60,
        completed_tasks=2,
        total_tasks=10,
    )
    assert res["at_risk"] is True
    assert res["time_ratio"] == 0.5
    assert res["completion_ratio"] == 0.2
    assert res["risk_level"] == "medium"
    assert "Đã trôi qua 50% thời gian" in res["reason"]


def test_calculate_risk_severe_delay_at_risk_high():
    # Đã qua 80% thời gian (48/60 ngày), mới hoàn thành 10% task (1/10 < 25%) -> Nguy cơ cao
    res = calculate_onboarding_risk(
        days_elapsed=48,
        total_days=60,
        completed_tasks=1,
        total_tasks=10,
    )
    assert res["at_risk"] is True
    assert res["time_ratio"] == 0.8
    assert res["completion_ratio"] == 0.1
    assert res["risk_level"] == "high"


def test_calculate_risk_zero_tasks_or_days():
    # Nhân viên chưa được gán task nào (0 task) -> Không báo lỗi và không phạt at_risk
    res_no_task = calculate_onboarding_risk(
        days_elapsed=35,
        total_days=60,
        completed_tasks=0,
        total_tasks=0,
    )
    assert res_no_task["at_risk"] is False
    assert res_no_task["completion_ratio"] == 1.0

    # Ngày bắt đầu là hôm nay (0 ngày)
    res_day_zero = calculate_onboarding_risk(
        days_elapsed=0,
        total_days=60,
        completed_tasks=0,
        total_tasks=5,
    )
    assert res_day_zero["at_risk"] is False
    assert res_day_zero["time_ratio"] == 0.0


class MockMappingsResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None


@pytest.mark.asyncio
async def test_scan_at_risk_employees_and_escalate():
    emp_normal_id = uuid4()
    emp_risk_id = uuid4()
    ref_date = date(2026, 10, 6)

    # 1 nhân viên tiến độ tốt (start 20 ngày trước, xong 3/4 task)
    # 1 nhân viên tiến độ chậm (start 40 ngày trước, xong 1/8 task < 25%)
    mock_rows = [
        {
            "employee_id": emp_normal_id,
            "employee_name": "Trần Văn An",
            "department": "Khoa Ngoại",
            "start_date": date(2026, 9, 16),  # 20 ngày trước / 60 ngày = 33%
            "contract_type": "probation",
            "plan_id": uuid4(),
            "total_tasks": 4,
            "completed_tasks": 3,
            "thread_id": uuid4(),
        },
        {
            "employee_id": emp_risk_id,
            "employee_name": "Lê Thị Bình",
            "department": "Khoa Nhi",
            "start_date": date(2026, 8, 27),  # 40 ngày trước / 60 ngày = 66%
            "contract_type": "probation",
            "plan_id": uuid4(),
            "total_tasks": 8,
            "completed_tasks": 1,  # 1/8 = 12.5% < 25% -> at_risk!
            "thread_id": uuid4(),
        },
    ]

    session = AsyncMock()
    # First call: query employees
    # Second call: check existing escalation (returns None)
    session.execute.side_effect = [
        MockMappingsResult(mock_rows),
        MockMappingsResult([]),  # Chưa có escalation nào
        AsyncMock(),            # Insert escalation
    ]

    at_risk_list = await scan_at_risk_employees(session, reference_date=ref_date)

    assert len(at_risk_list) == 1
    assert at_risk_list[0]["employee_id"] == emp_risk_id
    assert at_risk_list[0]["at_risk"] is True
    assert at_risk_list[0]["employee_name"] == "Lê Thị Bình"
    session.commit.assert_awaited_once()
