"""HR use cases: roster, plan edits, approvals, escalations, knowledge and notices."""

import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents import access
from backend.domain import EmployeeStatus
from backend.exceptions import ConflictError, ForbiddenError, InvalidInputError, NotFoundError
from backend.models.api import (
    AccountDeactivation,
    ApprovalDecision,
    EmployeeDetail,
    EmployeeSummary,
    EscalationAnswer,
    HRPlanItemCreate,
    HRPlanItemPatch,
    NoticeCreate,
)
from backend.models.auth import AuthenticatedUser, SecurityEvent
from backend.repositories import employees as employees_repo
from backend.repositories import hr as hr_repo
from backend.repositories.knowledge import list_prompt_injection_events
from backend.repositories.onboarding import list_checklist
from backend.services.plans.draft import action_type_for
from backend.services.plans.progress import learning_progress

_FILTER_KEYS = {"department", "status"}


def parse_roster_filter(
    raw: str | None, *, department: str | None, status: str | None
) -> tuple[str | None, str | None]:
    """Fold the legacy `filter` JSON parameter onto the explicit query params."""
    if not raw:
        return department, status
    try:
        filters = json.loads(raw)
        if not isinstance(filters, dict) or set(filters) - _FILTER_KEYS:
            raise ValueError
        department = filters.get("department", department)
        status = filters.get("status", status)
        if status is not None and not EmployeeStatus.allows(status):
            raise ValueError
    except (json.JSONDecodeError, ValueError) as exc:
        raise InvalidInputError("filter phải là JSON hợp lệ chỉ gồm department và status") from exc
    return department, status


async def list_security_events(session: AsyncSession) -> list[SecurityEvent]:
    rows = await list_prompt_injection_events(session)
    return [SecurityEvent.model_validate(row) for row in rows]


async def list_employees(
    session: AsyncSession, *, department: str | None, status: str | None, raw_filter: str | None
) -> list[EmployeeSummary]:
    department, status = parse_roster_filter(raw_filter, department=department, status=status)
    rows = await employees_repo.list_summaries(session, department=department, status=status)
    return [EmployeeSummary.model_validate(row) for row in rows]


async def get_employee_detail(
    session: AsyncSession, employee_id: UUID, *, department: str | None = None
) -> EmployeeDetail:
    """`department` khác None thì hồ sơ ngoài khoa đó trả 404 (`routes/department.py`)."""
    row = await employees_repo.get_detail(session, employee_id, department=department)
    if not row:
        raise NotFoundError("Hồ sơ không tồn tại")
    data = dict(row)
    data["email"] = str(data["email"]) if data["email"] else None
    data["checklist"] = [dict(item) for item in await list_checklist(session, employee_id)]
    data["learning"] = learning_progress(data["checklist"])
    return EmployeeDetail.model_validate(data)


async def patch_plan_item(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    plan_id: UUID,
    item_id: UUID,
    payload: HRPlanItemPatch,
) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    reason = changes.pop("reason", None)
    if not changes:
        raise InvalidInputError("Cần ít nhất một trường để cập nhật")
    if changes.get("status") == "done":
        changes["completed_at"] = datetime.now(UTC)
        changes["completed_by"] = user.user_id
    row = await hr_repo.patch_plan_item(
        session, plan_id=plan_id, item_id=item_id, changes=changes, actor_user_id=user.user_id, reason=reason
    )
    if not row:
        raise NotFoundError("Mục checklist không tồn tại trong lộ trình")
    return row


async def add_plan_item(
    session: AsyncSession, user: AuthenticatedUser, *, plan_id: UUID, payload: HRPlanItemCreate
) -> dict[str, Any]:
    """Thêm một công việc ngoài quy trình có sẵn (ONB-03).

    `action_type` suy ở server bằng cùng hàm lúc dựng lộ trình nháp, nên một mục HR thêm tay và
    một mục agent sinh ra có cùng widget cho cùng kiểu việc — FE không phải suy lại lần nữa.
    """
    values = payload.model_dump(exclude={"reason"})
    values["action_type"] = action_type_for(payload.verify_by, payload.topic_key)
    row = await hr_repo.add_plan_item(
        session, plan_id=plan_id, values=values, actor_user_id=user.user_id, reason=payload.reason
    )
    if not row:
        raise NotFoundError("Lộ trình không tồn tại hoặc không còn hoạt động")
    return row


async def delete_plan_item(
    session: AsyncSession, user: AuthenticatedUser, *, plan_id: UUID, item_id: UUID
) -> dict[str, str]:
    if not await hr_repo.delete_plan_item(
        session, plan_id=plan_id, item_id=item_id, actor_user_id=user.user_id
    ):
        raise ConflictError("Chỉ xoá được công việc do HR thêm, khi chưa có ai làm gì trên nó")
    return {"status": "deleted"}


async def deactivate_employee_account(
    session: AsyncSession, user: AuthenticatedUser, *, employee_id: UUID, payload: AccountDeactivation
) -> dict[str, Any]:
    """Vô hiệu hoá quyền đăng nhập của một người mới, giữ nguyên hồ sơ và lộ trình."""
    row = await hr_repo.deactivate_employee_account(
        session, employee_id=employee_id, actor_user_id=user.user_id, reason=payload.reason
    )
    if row is None:
        if await employees_repo.get_detail(session, employee_id) is None:
            raise NotFoundError("Không tìm thấy nhân viên này")
        raise ConflictError("Nhân viên này không có tài khoản đang hoạt động")
    return {"status": "deactivated", "login_email": row["login_email"]}


async def list_approvals(session: AsyncSession, status: str) -> list[dict[str, Any]]:
    return await hr_repo.list_approvals(session, status)


async def decide_approval(
    session: AsyncSession, user: AuthenticatedUser, *, approval_id: UUID, payload: ApprovalDecision
) -> dict[str, Any]:
    status = "approved" if payload.decision == "approve" else "rejected"
    pending = await hr_repo.pending_approval(session, approval_id)
    if not pending:
        previous = await hr_repo.replay_approval_decision(
            session, approval_id=approval_id, status=status, reason=payload.reason, actor_user_id=user.user_id
        )
        if previous and previous["kind"] == "system_access" and previous["plan_item_id"]:
            return await access.decide(approval_id, session, {
                "status": status, "reason": payload.reason, "actor_user_id": str(user.user_id)
            })
        raise NotFoundError("Yêu cầu không tồn tại hoặc đã xử lý")
    if pending["kind"] == "system_access" and pending["plan_item_id"]:
        return await access.decide(approval_id, session, {
            "status": status, "reason": payload.reason, "actor_user_id": str(user.user_id)
        })
    row = await hr_repo.decide_approval(
        session,
        approval_id=approval_id,
        status=status,
        reason=payload.reason,
        actor_user_id=user.user_id,
    )
    if not row:
        raise NotFoundError("Yêu cầu không tồn tại hoặc đã xử lý")
    return row


async def list_escalations(session: AsyncSession) -> list[dict[str, Any]]:
    return await hr_repo.list_open_escalations(session)


async def answer_escalation(session: AsyncSession, *, escalation_id: UUID, payload: EscalationAnswer) -> dict[str, Any]:
    row = await hr_repo.answer_escalation(session, escalation_id=escalation_id, answer=payload.answer)
    if not row:
        raise NotFoundError("Câu hỏi chuyển HR không tồn tại hoặc đã trả lời")
    if payload.added_to_kb:
        row["warning"] = "Câu trả lời đã lưu nhưng chưa được lập chỉ mục vào knowledge base."
    return row


async def create_changeset(session: AsyncSession, user: AuthenticatedUser, *, title: str) -> dict[str, Any]:
    return await hr_repo.create_changeset(session, title=title, actor_user_id=user.user_id)


async def publish_changeset(session: AsyncSession, changeset_id: UUID, actor_user_id: UUID) -> dict[str, Any]:
    if await hr_repo.count_staged_documents(session, changeset_id) == 0:
        raise ConflictError("Changeset chưa có tài liệu staging để publish")
    row = await hr_repo.publish_changeset(session, changeset_id, actor_user_id)
    if not row:
        raise NotFoundError("Changeset không tồn tại hoặc không thể publish")
    return row


async def create_notice(session: AsyncSession, user: AuthenticatedUser, payload: NoticeCreate) -> dict[str, Any]:
    if payload.expires_at <= max(payload.effective_from, datetime.now(UTC)):
        raise InvalidInputError("Ngày kết thúc phải sau ngày bắt đầu và ở tương lai")
    row = await hr_repo.create_notice(
        session,
        title=payload.title,
        body=payload.body,
        priority=payload.priority,
        topic_key=payload.topic_key,
        scope=payload.scope,
        authority=payload.authority,
        effective_from=payload.effective_from,
        expires_at=payload.expires_at,
        actor_user_id=user.user_id,
    )
    if not row:
        raise ForbiddenError("Không tìm thấy hồ sơ HR")
    return row


async def readiness(session: AsyncSession, on_date: date | None) -> dict[str, Any]:
    target = on_date or datetime.now(UTC).date()
    return {"date": target.isoformat(), "employees": await employees_repo.list_starting_on(session, target)}
