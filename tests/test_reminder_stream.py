from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.api.routes import employee


class EmptyQueue:
    async def get(self):
        raise TimeoutError


@pytest.mark.asyncio
async def test_scheduler_reminder_reaches_employee_stream(monkeypatch):
    employee_id = uuid4()
    latest = AsyncMock(side_effect=[10, 11])
    monkeypatch.setattr(employee, "_latest_reminder_id", latest)
    monkeypatch.setattr(employee, "subscribe_employee", AsyncMock(return_value=EmptyQueue()))
    monkeypatch.setattr(employee, "unsubscribe_employee", AsyncMock())
    request = SimpleNamespace(is_disconnected=AsyncMock(return_value=False))
    user = SimpleNamespace(employee_id=employee_id)

    response = await employee.checklist_stream(user, request)
    stream = response.body_iterator
    assert "event: connected" in await anext(stream)
    assert "event: checklist_updated" in await anext(stream)
    await stream.aclose()
    assert latest.await_count == 2
