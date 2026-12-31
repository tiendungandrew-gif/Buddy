"""commit_item turns one approved intake row into a person, atomically and once (spec hr-intake)."""

import json
from datetime import date
from uuid import UUID

import pytest

from backend.exceptions import ConflictError
from backend.repositories import intake as intake_repo

ACTOR = UUID("11111111-0000-0000-0000-000000000002")
STAFF_ID = UUID("22222222-0000-0000-0000-000000000001")
EMPLOYEE_ID = UUID("33333333-0000-0000-0000-000000000001")
PLAN_ID = UUID("44444444-0000-0000-0000-000000000001")
SET_ID = UUID("55555555-0000-0000-0000-000000000001")
BATCH_ID = UUID("66666666-0000-0000-0000-000000000001")
ITEM_ID = UUID("77777777-0000-0000-0000-000000000001")
MANAGER_ID = UUID("88888888-0000-0000-0000-000000000001")

ROSTER = {
    "ho_ten": "Nguyễn Văn Nam",
    "email_ca_nhan": "nam@gmail.com",
    "vi_tri": "Điều dưỡng",
    "phong_ban": "Khoa Nội",
    "chi_nhanh": "CS1",
    "loai_hd": "probation",
    "ngay_bat_dau": date(2026, 10, 1).isoformat(),
    "ca_lam": "office",
    "email_quan_ly": "sim-manager-noi@bx.example",
}
DRAFT = [
    {
        "source_key": "health-check",
        "origin": "requirement",
        "title": "Khám sức khoẻ",
        "phase": "preboarding",
        "offset_days": -3,
        "verify_by": "approver",
        "required": True,
        "weight": 2,
    }
]


def intake_row(**overrides) -> dict:
    return {
        "status": "needs_review",
        "roster": ROSTER,
        "draft_items": DRAFT,
        "requirement_set_id": SET_ID,
        "flags": [],
        "photo": None,
        "instruction_acknowledged": False,
        "created_employee_id": None,
    } | overrides


class FakeResult:
    def __init__(self, scalar=None, rows=None, all_rows=None):
        self._scalar, self._rows, self._all = scalar, rows or [], all_rows or []

    def scalar_one(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._scalar

    def mappings(self):
        return self

    def one_or_none(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return self._all


class FakeSession:
    """Records statement order and whether the transaction committed."""

    def __init__(self, *, row=None, fail_on: str | None = None):
        self.row, self.fail_on = row, fail_on
        self.events: list[str] = []
        self.statements: list[str] = []
        self.parameters: list[dict | None] = []

    async def commit(self):
        self.events.append("commit")

    async def rollback(self):
        self.events.append("rollback")

    async def execute(self, statement, params=None):
        sql = " ".join(str(statement).split())
        self.statements.append(sql)
        self.parameters.append(params)
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("database write failed")
        if "FOR UPDATE" in sql:
            return FakeResult(rows=[self.row] if self.row else [])
        if "FROM staff WHERE" in sql:
            return FakeResult(all_rows=[("sim-manager-noi@bx.example", MANAGER_ID)])
        if "INSERT INTO staff" in sql:
            return FakeResult(scalar=STAFF_ID)
        if "INSERT INTO employees" in sql:
            return FakeResult(scalar=EMPLOYEE_ID)
        if "INSERT INTO onboarding_plans" in sql:
            return FakeResult(scalar=PLAN_ID)
        return FakeResult()

    def wrote(self, fragment: str) -> bool:
        return any(fragment in sql for sql in self.statements)


async def commit(session):
    return await intake_repo.commit_item(
        session, batch_id=BATCH_ID, item_id=ITEM_ID, actor_user_id=ACTOR, password_hash="hashed"
    )


@pytest.mark.asyncio
async def test_commit_writes_person_plan_audit_and_purges_cv_in_one_transaction():
    session = FakeSession(row=intake_row())
    result = await commit(session)

    assert result.employee_id == EMPLOYEE_ID and not result.already_created
    assert session.events == ["commit"]
    order = [
        "FOR UPDATE",
        "INSERT INTO staff",
        "INSERT INTO users",
        "INSERT INTO employees",
        "INSERT INTO onboarding_plans",
        "INSERT INTO plan_items",
        "INSERT INTO audit_log",
        "SET status = 'created'",
    ]
    positions = [next(i for i, sql in enumerate(session.statements) if step in sql) for step in order]
    assert positions == sorted(positions)
    assert session.wrote("cv_text = NULL, profile = NULL")


@pytest.mark.asyncio
async def test_missing_cv_photo_adds_required_upload_task():
    session = FakeSession(row=intake_row(photo=None, flags=["no_photo"]))
    await commit(session)
    items = json.loads(next(params["items"] for sql, params in zip(session.statements, session.parameters)
                            if "INSERT INTO plan_items" in sql))
    assert items[-1]["source_key"] == "employee-photo"
    assert items[-1]["required"] and items[-1]["action_type"] == "upload"
    assert not session.wrote("UPDATE employees SET photo")


@pytest.mark.asyncio
async def test_cv_photo_moves_to_employee_without_upload_task():
    session = FakeSession(row=intake_row(photo=b"portrait", flags=["has_photo"]))
    await commit(session)
    items = json.loads(next(params["items"] for sql, params in zip(session.statements, session.parameters)
                            if "INSERT INTO plan_items" in sql))
    assert not any(item.get("source_key") == "employee-photo" for item in items)
    assert any(params and params.get("photo") == b"portrait" for params in session.parameters)


@pytest.mark.asyncio
async def test_second_commit_returns_the_first_result_and_writes_nothing():
    session = FakeSession(row=intake_row(status="created", created_employee_id=EMPLOYEE_ID))
    result = await commit(session)
    assert result.already_created and result.employee_id == EMPLOYEE_ID
    assert not session.wrote("INSERT INTO")
    assert session.events == ["commit"]  # the row lock is released on the early return too


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", ["INSERT INTO employees", "INSERT INTO plan_items", "INSERT INTO audit_log"])
async def test_failure_anywhere_rolls_back_the_whole_person(failing):
    session = FakeSession(row=intake_row(), fail_on=failing)
    with pytest.raises(RuntimeError):
        await commit(session)
    assert session.events == ["rollback"]
    assert not session.wrote("SET status = 'created'")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "row",
    [
        intake_row(flags=["duplicate"]),
        intake_row(flags=["instruction_like_content"]),
        intake_row(status="extracting"),
        intake_row(draft_items=None),
    ],
)
async def test_blocked_or_unready_rows_are_refused(row):
    session = FakeSession(row=row)
    with pytest.raises(ConflictError):
        await commit(session)
    assert not session.wrote("INSERT INTO staff")
    assert session.events == ["rollback"]


@pytest.mark.asyncio
async def test_acknowledged_instruction_flag_no_longer_blocks():
    session = FakeSession(row=intake_row(flags=["instruction_like_content"], instruction_acknowledged=True))
    assert (await commit(session)).employee_id == EMPLOYEE_ID


@pytest.mark.asyncio
async def test_update_item_rejects_columns_outside_the_whitelist():
    with pytest.raises(ValueError, match="created_employee_id"):
        await intake_repo.update_item(FakeSession(), BATCH_ID, ITEM_ID, {"created_employee_id": EMPLOYEE_ID})


@pytest.mark.asyncio
async def test_patch_plan_item_rejects_columns_outside_the_whitelist():
    from uuid import uuid4

    from backend.repositories import hr as hr_repo

    with pytest.raises(ValueError, match="status_evil"):
        await hr_repo.patch_plan_item(
            FakeSession(), plan_id=uuid4(), item_id=uuid4(), changes={"status_evil": "x"}, actor_user_id=ACTOR
        )


@pytest.mark.asyncio
async def test_hr_cannot_close_photo_task_without_photo_upload():
    from backend.repositories import hr as hr_repo

    session = FakeSession(row={"source_key": "employee-photo"})
    with pytest.raises(ConflictError, match="tải ảnh"):
        await hr_repo.patch_plan_item(
            session, plan_id=PLAN_ID, item_id=ITEM_ID, changes={"status": "done"}, actor_user_id=ACTOR,
            reason="Đã xem",
        )
