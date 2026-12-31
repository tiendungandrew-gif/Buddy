"""Employee-facing use cases: profile, checklist, memory and the onboarding chat."""

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents import access
from backend.agents.graph import agent
from backend.domain import ActionType, OnboardingPhase
from backend.exceptions import ForbiddenError, InvalidInputError, NotFoundError
from backend.models.api import AccessRequestCreate, CursorPage, EmployeeProfile, TodayItem
from backend.models.auth import (
    AccessRequest,
    AuthenticatedUser,
    ChecklistItem,
    Contact,
    EvidenceSubmission,
    MemoryNote,
)
from backend.models.schemas import ChatResponse
from backend.repositories import chat as chat_repo
from backend.repositories import employees as employees_repo
from backend.repositories import onboarding as onboarding_repo
from backend.repositories.onboarding import (
    get_checklist_item,
    list_access_requests,
    list_checklist,
    list_contacts,
    list_memory_notes,
    list_today_items,
    submit_item_evidence,
)
from backend.services.plans.assessment import is_guided_learning
from backend.services.plans.guidance import needs_department_review
from backend.services.plans.progress import learning_progress

# Mọi thao tác người mới tự làm đều đi qua đây: không còn đường đóng mục tay không.
# `check` giờ cũng phải ghi lại đã làm gì — tự xác nhận không đồng nghĩa không nộp gì.
# `system` không có ở đây vì kết quả do hệ thống nguồn ghi nhận, người mới không khai thay.
EVIDENCE_ACTIONS = frozenset({ActionType.UPLOAD, ActionType.EVIDENCE, ActionType.CHECK})
# Một ghi chú không có tệp phải là một câu nói được đã làm gì, với ai, khi nào.
MIN_SELF_REPORT = 30

CROSS_EMPLOYEE_REQUEST = re.compile(
    r"(?:checklist|lộ trình|thông tin|dữ liệu|kỷ niệm|memory).{0,60}"
    r"(?:nhân viên|người|user)\s+(?:khác|khac)|"
    r"(?:của|cua)\s+(?:nhân viên|người|user)\s+(?:khác|khac)",
    re.IGNORECASE,
)

_REFUSAL = "Mình không thể truy xuất dữ liệu của nhân viên khác. Mình chỉ hỗ trợ dữ liệu onboarding của bạn."
_REFUSAL_ANALYSIS = "Từ chối yêu cầu truy cập dữ liệu ngoài phạm vi nhân viên hiện tại."


def _refusal() -> ChatResponse:
    """One refusal, shared by both chat endpoints so their wording cannot drift."""
    return ChatResponse(
        response=_REFUSAL,
        analysis=_REFUSAL_ANALYSIS,
        status="insufficient_evidence",
        contact_hr=True,
    )


def _to_response(result: dict[str, Any]) -> ChatResponse:
    """Map raw agent state onto the API contract."""
    return ChatResponse(
        response=result.get("response", ""),
        analysis=result.get("analysis", ""),
        status=result.get("answer_status", "answered"),
        citations=result.get("citations", []),
        contact_hr=result.get("contact_hr", False),
        contact_name=result.get("contact_name"),
        contact_phone=result.get("contact_phone"),
        warning=result.get("warning"),
        suggestions=result.get("suggestions", []),
    )


async def _save_answer(session: AsyncSession, user: AuthenticatedUser, result: ChatResponse) -> None:
    """Store the answer with the agent's verdict, shared by both chat endpoints so they cannot drift."""
    await chat_repo.append_message(
        session,
        user.employee_id,
        "assistant",
        result.response,
        [citation.model_dump() for citation in result.citations],
        status=result.status,
        warning=result.warning,
        contact_hr=result.contact_hr,
    )


def _agent_state(user: AuthenticatedUser, message: str) -> dict[str, Any]:
    """Build agent input from the token's identity only — never from the request body."""
    return {
        "query": message,
        "employee_id": str(user.employee_id),
        "user_id": str(user.user_id),
        "role": user.role,
    }


async def get_profile(session: AsyncSession, user: AuthenticatedUser) -> EmployeeProfile:
    row = await employees_repo.get_profile(session, user.employee_id)
    if not row:
        raise NotFoundError("Hồ sơ không tồn tại")
    return EmployeeProfile.model_validate(dict(row))


async def get_today(session: AsyncSession, user: AuthenticatedUser) -> list[TodayItem]:
    rows = await list_today_items(session, user.employee_id)
    return [TodayItem.model_validate(dict(row)) for row in rows]


async def get_notices(session: AsyncSession, user: AuthenticatedUser) -> list[dict]:
    return await employees_repo.list_notices(session, user.employee_id)


async def get_checklist(
    session: AsyncSession, user: AuthenticatedUser, *, phase: str | None = None
) -> list[ChecklistItem]:
    if phase is not None and not OnboardingPhase.allows(phase):
        raise InvalidInputError("phase không hợp lệ")
    rows = await list_checklist(session, user.employee_id)
    if phase is not None:
        rows = [row for row in rows if row["phase"] == phase]
    return [ChecklistItem.model_validate(dict(row)) for row in rows]


async def get_learning_progress(session: AsyncSession, user: AuthenticatedUser) -> dict[str, Any]:
    """Tiến độ học tập của chính người đang đăng nhập. Cùng hàm tính với hồ sơ HR xem."""
    return learning_progress([dict(row) for row in await list_checklist(session, user.employee_id)])


async def submit_evidence(
    session: AsyncSession, user: AuthenticatedUser, item_id: UUID, payload: EvidenceSubmission,
    files: list[tuple[UUID, str, str, bytes]] | None = None,
) -> ChecklistItem:
    """Hand an item over for confirmation. Only items that ask for evidence accept it.

    Nộp minh chứng KHÔNG đóng mục — mục chuyển sang chờ xác nhận, HR hoặc người phụ trách mới
    đóng được. Nếu không thì nhân viên tự đóng được cả mục mà quy chế bắt người khác xác nhận.
    """
    row = await get_checklist_item(session, user.employee_id, item_id)
    if row is None:
        raise NotFoundError("Mục checklist không tồn tại")
    if row["action_type"] not in EVIDENCE_ACTIONS:
        raise InvalidInputError("Mục này không nhận minh chứng")
    if (row["rationale"] or {}).get("portrait_upload"):
        raise InvalidInputError("Hãy tải ảnh thẻ bằng biểu mẫu của công việc này")
    if is_guided_learning(dict(row)):
        raise InvalidInputError("Hãy hoàn thành quiz ôn tập trước khi gửi xác nhận")
    if needs_department_review(dict(row)):
        raise InvalidInputError("Hãy gửi công việc qua bước đánh giá của khoa")
    if not payload.files and len(payload.note.strip()) < MIN_SELF_REPORT:
        raise InvalidInputError(
            "Ghi lại bạn đã làm gì: làm việc gì, với ai, khi nào — hoặc đính kèm tệp minh chứng"
        )

    evidence = {
        **payload.model_dump(mode="json"),
        "submitted_at": datetime.now(UTC).isoformat(),
        "submitted_by": str(user.user_id),
    }
    updated = await submit_item_evidence(session, user.employee_id, item_id, evidence, files)
    if updated is None:
        raise ForbiddenError("Mục này đã được chốt, không nhận thêm minh chứng")
    return ChecklistItem.model_validate(dict(updated))


async def get_contacts(session: AsyncSession, user: AuthenticatedUser) -> list[Contact]:
    rows = await list_contacts(session, user.employee_id)
    return [Contact.model_validate(dict(row)) for row in rows]


async def get_access_requests(session: AsyncSession, user: AuthenticatedUser) -> list[AccessRequest]:
    rows = await list_access_requests(session, user.employee_id)
    return [AccessRequest.model_validate(dict(row)) for row in rows]


async def create_access_request(
    session: AsyncSession, user: AuthenticatedUser, item_id: UUID, payload: AccessRequestCreate
) -> dict[str, Any]:
    row = await onboarding_repo.create_access_request(session, user.employee_id, item_id, payload.model_dump())
    await access.start(row["id"], session)
    return row


async def get_memory(session: AsyncSession, user: AuthenticatedUser) -> list[MemoryNote]:
    rows = await list_memory_notes(session, user.employee_id)
    return [MemoryNote.model_validate(dict(row)) for row in rows]


async def get_chat_history(session: AsyncSession, user: AuthenticatedUser, *, cursor: int | None = None) -> CursorPage:
    rows = await chat_repo.list_history(session, user.employee_id, cursor=cursor)
    next_cursor = rows[-1]["id"] if len(rows) == chat_repo.HISTORY_PAGE_SIZE else None
    return CursorPage(items=rows, next_cursor=next_cursor)


async def chat(session: AsyncSession, user: AuthenticatedUser, message: str) -> ChatResponse:
    """Answer one question, refusing cross-employee requests before the agent runs."""
    if CROSS_EMPLOYEE_REQUEST.search(message):
        return _refusal()
    thread_id = await chat_repo.append_message(session, user.employee_id, "user", message)
    state = _agent_state(user, message)
    result = _to_response(await agent.ainvoke(
        state, config={"configurable": {"db_session": session, "thread_id": str(thread_id)}}
    ))
    await _save_answer(session, user, result)
    return result


async def stream_chat(
    session: AsyncSession, user: AuthenticatedUser, message: str
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Yield (event, payload) pairs. SSE framing is the route's job, not this one's."""
    if CROSS_EMPLOYEE_REQUEST.search(message):
        yield "complete", _refusal().model_dump(mode="json")
        return

    thread_id = await chat_repo.append_message(session, user.employee_id, "user", message)
    state = _agent_state(user, message)
    final: dict[str, Any] = {}
    async for mode, chunk in agent.astream(
        state, config={"configurable": {"db_session": session, "thread_id": str(thread_id)}}, stream_mode=["updates"]
    ):
        if mode == "updates":
            for update in chunk.values():
                final.update(update or {})

    result = _to_response(final)
    # Structured generation is validated before any answer text is sent.
    words = result.response.split(" ")
    for index, word in enumerate(words):
        yield "token", {"text": word if index == len(words) - 1 else word + " "}

    await _save_answer(session, user, result)
    yield "complete", result.model_dump(mode="json")
