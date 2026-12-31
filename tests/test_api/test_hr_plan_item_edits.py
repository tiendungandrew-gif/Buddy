"""HR sửa, thêm và xoá công việc trên một lộ trình đang chạy (ONB-01, ONB-02, ONB-03).

Ba luật phải giữ, vì chúng là đường vòng qua cơ chế xác minh của nhân viên:
  - mục phủ yêu cầu bắt buộc giữ tiêu đề chuẩn của bộ yêu cầu;
  - mục đã chốt thì không viết lại tiêu đề/mô tả;
  - `action_type` do server suy, không nhận từ FE.
"""

from uuid import UUID, uuid4

import pytest

from backend.api.controllers import hr as controller
from backend.exceptions import ConflictError
from backend.models.api import HRPlanItemCreate
from backend.models.auth import AuthenticatedUser
from backend.repositories import hr as hr_repo

ACTOR = UUID("11111111-0000-0000-0000-000000000002")
PLAN_ID = UUID("44444444-0000-0000-0000-000000000001")
ITEM_ID = UUID("77777777-0000-0000-0000-000000000001")
HR_USER = AuthenticatedUser(user_id=ACTOR, role="hr", employee_id=None, email="hr@bx.example")


def plan_item(**overrides) -> dict:
    return {
        "id": ITEM_ID,
        "source_key": None,
        "origin": "hr",
        "title": "Gặp người hướng dẫn",
        "description": None,
        "status": "pending",
        "required": False,
        "action_type": "check",
        "verify_by": "self",
        "topic_key": None,
        "rationale": None,
        "evidence": None,
        "due_at": None,
    } | overrides


class Result:
    def __init__(self, row=None, scalar=None):
        self._row, self._scalar = row, scalar

    def mappings(self):
        return self

    def one_or_none(self):
        return self._row

    def one(self):
        return self._row

    def scalar_one_or_none(self):
        return self._scalar


class Session:
    """Trả mục cần sửa cho câu SELECT ... FOR UPDATE, ghi lại mọi câu đã chạy."""

    def __init__(self, *, row=None, plan=PLAN_ID, deleted=None):
        self.row, self.plan, self.deleted = row, plan, deleted
        self.statements: list[str] = []
        self.parameters: list[dict | None] = []
        self.committed = False

    async def commit(self):
        self.committed = True

    async def execute(self, statement, params=None):
        sql = " ".join(str(statement).split())
        self.statements.append(sql)
        self.parameters.append(params)
        if "FOR UPDATE" in sql:
            return Result(row=self.row)
        if "FROM onboarding_plans WHERE id" in sql:
            return Result(scalar=self.plan)
        if sql.startswith("DELETE FROM plan_items"):
            return Result(scalar=self.deleted)
        if "RETURNING" in sql:
            return Result(row=plan_item())
        return Result()

    def wrote(self, fragment: str) -> bool:
        return any(fragment in sql for sql in self.statements)


async def patch(session, changes, **kwargs):
    return await hr_repo.patch_plan_item(
        session, plan_id=PLAN_ID, item_id=ITEM_ID, changes=changes, actor_user_id=ACTOR, **kwargs
    )


# --- ONB-02: mô tả sửa được, kể cả trên mục bắt buộc --------------------------------------


@pytest.mark.asyncio
async def test_description_reaches_the_update():
    session = Session(row=plan_item())
    await patch(session, {"description": "1. Nhận chìa khoá tủ\n2. Ký biên bản"})
    assert session.wrote("UPDATE plan_items SET description = :description")
    assert session.committed


@pytest.mark.asyncio
async def test_mandatory_item_keeps_its_title_but_takes_a_description():
    """Tiêu đề mục phủ yêu cầu là tiêu đề chuẩn của bộ yêu cầu — đổi nó là đứt `source_key`."""
    requirement = plan_item(origin="requirement", source_key="health-check", required=True)
    with pytest.raises(ConflictError, match="tiêu đề chuẩn"):
        await patch(Session(row=requirement), {"title": "Khám sức khoẻ (sửa tay)"})

    session = Session(row=requirement)
    await patch(session, {"description": "Khám ở cơ sở 1, mang theo CCCD."})
    assert session.wrote("UPDATE plan_items SET description = :description")


@pytest.mark.asyncio
async def test_closed_item_text_is_not_rewritten_after_the_fact():
    for status in ("done", "skipped"):
        with pytest.raises(ConflictError, match="đã chốt"):
            await patch(Session(row=plan_item(status=status)), {"title": "Đổi tên sau khi đã ký"})


# --- ONB-03: thêm việc ngoài quy trình ----------------------------------------------------


@pytest.mark.asyncio
async def test_added_item_gets_its_action_type_from_the_server():
    """FE không gửi `action_type`: việc có người xác nhận phải là nộp minh chứng, không phải ô tích."""
    session = Session()
    payload = HRPlanItemCreate(
        title="Bàn giao chìa khoá tủ thuốc", phase="week1", verify_by="approver",
        reason="Khoa yêu cầu riêng cho ca trực đêm.",
    )
    await controller.add_plan_item(
        session, HR_USER,
        plan_id=PLAN_ID, payload=payload,
    )
    values = next(p for sql, p in zip(session.statements, session.parameters, strict=True)
                  if sql.startswith("INSERT INTO plan_items"))
    assert values["action_type"] == "evidence"
    assert session.wrote("INSERT INTO audit_log")


@pytest.mark.asyncio
async def test_adding_to_a_finished_plan_is_a_miss():
    from backend.exceptions import NotFoundError

    with pytest.raises(NotFoundError):
        await controller.add_plan_item(
            Session(plan=None), HR_USER,
            plan_id=PLAN_ID,
            payload=HRPlanItemCreate(title="Việc mới", phase="week1", reason="Lý do đủ dài để qua kiểm."),
        )


@pytest.mark.asyncio
async def test_delete_only_touches_hr_items_nobody_has_worked_on():
    session = Session(deleted=None)
    with pytest.raises(ConflictError, match="do HR thêm"):
        await controller.delete_plan_item(
            session, HR_USER,
            plan_id=PLAN_ID, item_id=ITEM_ID,
        )
    guard = next(sql for sql in session.statements if sql.startswith("DELETE FROM plan_items"))
    for clause in ("pi.origin='hr'", "pi.status='pending'", "pi.evidence IS NULL", "credential_documents"):
        assert clause in guard


@pytest.mark.asyncio
async def test_delete_audits_what_it_removed():
    session = Session(deleted=uuid4())
    assert await controller.delete_plan_item(
        session, HR_USER,
        plan_id=PLAN_ID, item_id=ITEM_ID,
    ) == {"status": "deleted"}
    assert session.wrote("INSERT INTO audit_log") and session.committed
