from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.api.routes import employee as routes
from backend.exceptions import InvalidInputError
from backend.models.api import ReadingAcknowledgment
from backend.models.auth import AuthenticatedUser


def test_preview_uses_context_around_the_cited_sentence():
    content = "Đầu văn bản. " + "A" * 600 + "Phải đọc nội quy." + "B" * 600
    assert "Phải đọc nội quy." in routes._source_excerpt(content, "Phải đọc nội quy.")


def test_preview_does_not_invent_missing_text():
    assert routes._source_excerpt("Văn bản khác", "Câu được giao") == "Câu được giao"


def test_reading_acknowledgment_rejects_incomplete_progress():
    with pytest.raises(ValidationError):
        ReadingAcknowledgment(document_id=uuid4(), version="1", progress=99, acknowledged=True)


@pytest.mark.asyncio
async def test_reading_acknowledgment_rejects_a_different_document(monkeypatch):
    item_id, employee_id, user_id, document_id = (uuid4() for _ in range(4))
    user = AuthenticatedUser(user_id=user_id, employee_id=employee_id, role="employee", email="a@example.test")
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value={
        "title": "Đọc nội quy", "status": "pending", "action_type": "evidence", "verify_by": "approver",
    }))
    monkeypatch.setattr(routes, "_checklist_source", AsyncMock(return_value={
        "id": document_id, "version": "2", "title": "Nội quy", "content": "Đọc nội quy.", "quote": "Đọc nội quy.",
    }))
    with pytest.raises(InvalidInputError):
        await routes.acknowledge_reading(item_id, ReadingAcknowledgment(
            document_id=uuid4(), version="2", progress=100, acknowledged=True,
        ), user, None)


@pytest.mark.asyncio
async def test_reading_acknowledgment_records_the_scoped_source(monkeypatch):
    item_id, employee_id, user_id, document_id = (uuid4() for _ in range(4))
    user = AuthenticatedUser(user_id=user_id, employee_id=employee_id, role="employee", email="a@example.test")
    item = {"id": item_id, "title": "Đọc nội quy", "phase": "day1", "status": "pending",
            "verify_by": "approver", "action_type": "evidence"}
    monkeypatch.setattr(routes.onboarding, "get_checklist_item", AsyncMock(return_value=item))
    monkeypatch.setattr(routes, "_checklist_source", AsyncMock(return_value={
        "id": document_id, "version": "2", "title": "Nội quy", "content": "Đọc nội quy.", "quote": "Đọc nội quy.",
    }))
    save = AsyncMock(return_value={**item, "status": "in_progress",
                                   "evidence": {"reading_receipt": {"document_id": str(document_id)}}})
    monkeypatch.setattr(routes.onboarding, "record_reading_acknowledgment", save)
    result = await routes.acknowledge_reading(item_id, ReadingAcknowledgment(
        document_id=document_id, version="2", progress=100, acknowledged=True,
    ), user, None)
    receipt = save.await_args.args[3]["reading_receipt"]
    assert receipt["acknowledged_by"] == str(user_id)
    assert receipt["excerpt_sha256"] and receipt["version"] == "2"
    # Đọc xong chưa xong việc: mục mở bài ôn tập lấy từ chính văn bản vừa đọc.
    assert result.status == "in_progress" and result.surface == "quiz"
