from io import BytesIO
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import UploadFile

from backend.api.controllers import employee
from backend.api.routes.department_reviews import read_audio
from backend.exceptions import InvalidInputError
from backend.models.auth import AuthenticatedUser, EvidenceSubmission
from backend.services.plans.guidance import needs_department_review


def practice_item():
    return {"title": "Trao đổi về thực hành Y học cổ truyền tại đơn vị",
            "action_type": "check", "verify_by": "self", "status": "pending",
            "rationale": None, "evidence": None}


def test_only_practice_discussion_requires_department_review():
    assert needs_department_review(practice_item())
    assert not needs_department_review({**practice_item(), "title": "Đọc và ký xác nhận nội quy"})
    assert not needs_department_review({**practice_item(), "action_type": "form"})
    assert needs_department_review({**practice_item(), "title": "Tên đã được cập nhật",
                                    "evidence": {"department_review": {"requested_at": "2026-10-04"}}})


@pytest.mark.asyncio
async def test_employee_cannot_self_complete_or_upload_evidence_for_practice(monkeypatch):
    """Ghi lại việc đã làm cũng không đóng được mục thực hành: phải qua bước đánh giá của khoa."""
    user = AuthenticatedUser(user_id=uuid4(), employee_id=uuid4(), role="employee", email="test@example.com")
    item_id = uuid4()
    monkeypatch.setattr(employee, "get_checklist_item", AsyncMock(return_value=practice_item()))
    submit = AsyncMock()
    monkeypatch.setattr(employee, "submit_item_evidence", submit)
    with pytest.raises(InvalidInputError):
        await employee.submit_evidence(
            None, user, item_id,
            EvidenceSubmission(note="Đã trao đổi với người hướng dẫn về thực hành sáng nay"),
        )
    submit.assert_not_awaited()


@pytest.mark.asyncio
async def test_audio_upload_requires_supported_header():
    valid = UploadFile(filename="reply.ogg", file=BytesIO(b"OggS" + b"a" * 20), headers={"content-type": "audio/ogg"})
    assert (await read_audio(valid))[0] == "audio/ogg"
    invalid = UploadFile(filename="reply.ogg", file=BytesIO(b"not audio"), headers={"content-type": "audio/ogg"})
    with pytest.raises(InvalidInputError):
        await read_audio(invalid)
