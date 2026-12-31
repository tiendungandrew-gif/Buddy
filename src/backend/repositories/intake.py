"""Intake batches: storing rows, claiming them for the LLM, and turning approved rows into people.

`commit_item` is the only path that creates an employee from a batch. It locks the row,
so a double click or two concurrent commits cannot create two people (PRD FR-2.9).
"""

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.db import unit_of_work
from backend.domain import IntakeFlag, IntakeItemStatus
from backend.exceptions import ConflictError, NotFoundError
from backend.models.api import EmployeeCreate
from backend.models.intake import employee_fields
from backend.repositories import employees as employees_repo
from backend.services.intake.rows import login_email, work_email_candidates, work_email_domain


async def provision_login_email(session: AsyncSession, *, full_name: str, personal_email: str | None) -> str | None:
    """Email công vụ duy nhất để đăng nhập: ten.ho@domain-buddy, trùng thì thêm số.

    Domain lấy từ host của BUDDY_WEB_URL. Chưa cấu hình domain thì dùng email cá
    nhân (dev) để commit không đứng hình. Kiểm tra trong đúng transaction gọi hàm
    nên hai dòng trùng tên trong một lô không cấp trùng; UNIQUE của users là chốt chặn.
    """
    domain = work_email_domain(get_settings().buddy_web_url)
    if not domain:
        return personal_email
    for attempt, candidate in enumerate(work_email_candidates(full_name, domain)):
        if attempt >= 1000:
            raise ConflictError("Không sinh được email công vụ duy nhất")
        taken = (
            await session.execute(text("SELECT 1 FROM users WHERE email = :email"), {"email": candidate})
        ).scalar_one_or_none()
        if taken is None:
            return candidate
    raise ConflictError("Không sinh được email công vụ duy nhất")  # pragma: no cover

STUCK_AFTER = "10 minutes"
PORTRAIT_TASK = {
    "source_key": "employee-photo",
    "origin": "hr",
    "title": "Bổ sung ảnh thẻ nhân viên",
    "description": "Tải ảnh chân dung rõ mặt để hoàn thiện hồ sơ nhân viên.",
    "phase": "preboarding",
    "offset_days": -1,
    "verify_by": "system",
    "action_type": "upload",
    "required": True,
    "weight": 1,
    "topic_key": None,
    "rationale": {"portrait_upload": True, "reason": "CV chưa có ảnh thẻ phù hợp"},
}
_ITEM_COLUMNS = """
    id, batch_id, row_number, roster, row_errors, cv_filename, match_method, requirement_set_id,
    draft_items, rejected_items, flags, instruction_acknowledged, status, created_employee_id,
    cv_text IS NOT NULL AS has_cv_text,
    (photo IS NOT NULL OR EXISTS (SELECT 1 FROM employees e WHERE e.id = created_employee_id AND e.photo IS NOT NULL)) AS has_photo,
    photo_source
"""
# PATCH may change only these; values stay bound, names never come from the caller.
_UPDATABLE = frozenset(
    {
        "roster",
        "row_errors",
        "flags",
        "draft_items",
        "rejected_items",
        "requirement_set_id",
        "status",
        "instruction_acknowledged",
        "profile",
        "cv_text",
    }
)
_JSON = frozenset({"roster", "row_errors", "draft_items", "rejected_items", "profile"})


def _bind(value: Any, name: str) -> Any:
    return json.dumps(value, default=str) if name in _JSON and value is not None else value


def _sql_value(name: str) -> str:
    return f"CAST(:{name} AS jsonb)" if name in _JSON else f":{name}"


async def purge_expired(session: AsyncSession) -> None:
    """Batches past their 7-day window go, with every row's CV text (PRD FR-2.11).
    Employees created from them are untouched: rows only reference them."""
    await session.execute(text("DELETE FROM intake_batches WHERE purge_after < now()"))
    await session.commit()


async def known_emails(session: AsyncSession, emails: set[str]) -> tuple[set[str], dict[str, UUID]]:
    """(emails that already log in, staff email → staff id) among the given emails."""
    wanted = sorted(e.lower() for e in emails if e)
    logins = await session.execute(text("SELECT lower(email) FROM users WHERE lower(email) = ANY(:e)"), {"e": wanted})
    staff = await session.execute(
        text("SELECT lower(email), id FROM staff WHERE lower(email) = ANY(:e) AND is_active"), {"e": wanted}
    )
    return {row[0] for row in logins.all()}, {row[0]: row[1] for row in staff.all()}


async def create_batch(
    session: AsyncSession, *, actor_user_id: UUID, roster_file: str, items: list[dict[str, Any]]
) -> UUID:
    """The batch and all its rows in one transaction: HR never sees half a batch."""
    async with unit_of_work(session):
        result = await session.execute(
            text("INSERT INTO intake_batches (created_by, roster_file) VALUES (:actor, :file) RETURNING id"),
            {"actor": actor_user_id, "file": roster_file},
        )
        batch_id = result.scalar_one()
        for item in items:
            names = ["batch_id", *item]
            await session.execute(
                text(
                    f"INSERT INTO intake_items ({', '.join(names)}) "  # noqa: S608 - names are code-defined keys
                    f"VALUES ({', '.join(_sql_value(n) for n in names)})"
                ),
                {"batch_id": batch_id, **{name: _bind(value, name) for name, value in item.items()}},
            )
    return batch_id


async def get_batch(session: AsyncSession, batch_id: UUID) -> tuple[dict, list[dict]]:
    batch = (
        (
            await session.execute(
                text("SELECT id, roster_file, status, created_at, purge_after FROM intake_batches WHERE id = :id"),
                {"id": batch_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    if batch is None:
        raise NotFoundError("Lô nhập không tồn tại")
    items = await session.execute(
        text(
            f"SELECT {_ITEM_COLUMNS} FROM intake_items WHERE batch_id = :id "  # noqa: S608
            "ORDER BY row_number NULLS LAST, cv_filename"
        ),
        {"id": batch_id},
    )
    return dict(batch), [dict(row) for row in items.mappings().all()]


async def get_item(session: AsyncSession, batch_id: UUID, item_id: UUID) -> dict:
    row = (
        (
            await session.execute(
                text(f"SELECT {_ITEM_COLUMNS}, cv_text FROM intake_items WHERE id = :id AND batch_id = :batch"),  # noqa: S608
                {"id": item_id, "batch": batch_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise NotFoundError("Dòng không tồn tại trong lô")
    return dict(row)


async def pending_item_ids(session: AsyncSession, batch_id: UUID) -> list[UUID]:
    result = await session.execute(
        text("SELECT id FROM intake_items WHERE batch_id = :b AND status = 'uploaded' ORDER BY row_number"),
        {"b": batch_id},
    )
    return [row[0] for row in result.all()]


async def claim(session: AsyncSession, item_id: UUID) -> dict | None:
    """uploaded → extracting, atomically, so one row is never planned twice."""
    row = (
        (
            await session.execute(
                text(
                    """
                UPDATE intake_items SET status = 'extracting', processing_started_at = now()
                WHERE id = :id AND status = 'uploaded'
                RETURNING id, roster, cv_text, requirement_set_id
                """
                ),
                {"id": item_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    await session.commit()
    return dict(row) if row else None


async def save_plan(
    session: AsyncSession, item_id: UUID, *, profile: dict, draft_items: list, rejected: list, flags: set[str]
) -> None:
    """extracting → needs_review with the checked draft; new flags are added, never replace old ones."""
    await session.execute(
        text(
            """
            UPDATE intake_items
            SET status = 'needs_review', profile = CAST(:profile AS jsonb),
                draft_items = CAST(:draft AS jsonb), rejected_items = CAST(:rejected AS jsonb),
                flags = ARRAY(SELECT DISTINCT unnest(flags || CAST(:flags AS text[]))),
                processing_started_at = NULL
            WHERE id = :id AND status = 'extracting'
            """
        ),
        {
            "id": item_id,
            "profile": json.dumps(profile, default=str),
            "draft": json.dumps(draft_items, default=str),
            "rejected": json.dumps(rejected, default=str),
            "flags": sorted(flags),
        },
    )
    await session.commit()


async def release_stuck(session: AsyncSession, batch_id: UUID) -> int:
    """Rows left in 'extracting' by a restart go back to 'uploaded' so they can be planned again."""
    result = await session.execute(
        text(
            f"""
            UPDATE intake_items SET status = 'uploaded', processing_started_at = NULL
            WHERE batch_id = :b AND status = 'extracting'
              AND processing_started_at < now() - interval '{STUCK_AFTER}'
            """  # noqa: S608 - constant interval
        ),
        {"b": batch_id},
    )
    await session.commit()
    return result.rowcount


async def update_item(session: AsyncSession, batch_id: UUID, item_id: UUID, changes: dict[str, Any]) -> None:
    """HR edits before creation. A created row is final (409)."""
    unknown = set(changes) - _UPDATABLE
    if unknown:
        raise ValueError(f"Không thể cập nhật trường: {sorted(unknown)}")
    assignments = ", ".join(f"{name} = {_sql_value(name)}" for name in changes)
    result = await session.execute(
        text(
            f"UPDATE intake_items SET {assignments} "  # noqa: S608 - names from _UPDATABLE
            "WHERE id = :id AND batch_id = :batch AND status NOT IN ('created', 'rejected')"
        ),
        {"id": item_id, "batch": batch_id, **{name: _bind(value, name) for name, value in changes.items()}},
    )
    await session.commit()
    if result.rowcount == 0:
        await get_item(session, batch_id, item_id)  # 404 when missing
        raise ConflictError("Dòng đã được tạo hoặc đã loại, không sửa được nữa")


async def refresh_batch_status(session: AsyncSession, batch_id: UUID) -> None:
    await session.execute(
        text(
            """
            UPDATE intake_batches b SET status = CASE
                WHEN EXISTS (SELECT 1 FROM intake_items i WHERE i.batch_id = b.id
                             AND i.status IN ('uploaded','extracting')) THEN 'processing'
                WHEN NOT EXISTS (SELECT 1 FROM intake_items i WHERE i.batch_id = b.id
                                 AND i.status NOT IN ('created','rejected')) THEN 'committed'
                ELSE 'ready' END
            WHERE b.id = :b
            """
        ),
        {"b": batch_id},
    )
    await session.commit()


@dataclass
class CommitResult:
    item_id: UUID
    employee_id: UUID | None
    already_created: bool = False
    error: str | None = None
    login_email: str | None = None  # tài khoản đăng nhập đã tạo, để HR đọc lại cho người mới


async def commit_item(
    session: AsyncSession, *, batch_id: UUID, item_id: UUID, actor_user_id: UUID, password_hash: str
) -> CommitResult:
    """One person, one transaction: staff, login, employee, active plan, audit, CV purge.

    The row is locked FOR UPDATE; a second call waits, then sees `created` and returns the
    first result. The unit of work releases the lock on every path, including early returns.
    """
    async with unit_of_work(session):
        row = (
            (
                await session.execute(
                    text(
                        """
                    SELECT status, roster, draft_items, requirement_set_id, flags, photo,
                           instruction_acknowledged, created_employee_id
                    FROM intake_items WHERE id = :id AND batch_id = :batch FOR UPDATE
                    """
                    ),
                    {"id": item_id, "batch": batch_id},
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFoundError("Dòng không tồn tại trong lô")
        if row["status"] == IntakeItemStatus.CREATED:
            return CommitResult(item_id, row["created_employee_id"], already_created=True)
        if row["status"] != IntakeItemStatus.NEEDS_REVIEW or row["draft_items"] is None:
            raise ConflictError("Dòng chưa sẵn sàng để tạo")
        if IntakeFlag.blocks(row["flags"], instruction_acknowledged=row["instruction_acknowledged"]):
            raise ConflictError("Dòng còn cờ chặn chưa xử lý")

        roster = row["roster"]
        employee = EmployeeCreate.model_validate(employee_fields(roster))
        _, staff_ids = await known_emails(session, {roster.get("email_quan_ly") or ""})
        login = await provision_login_email(session, full_name=employee.full_name, personal_email=login_email(roster))
        _, employee_id = await employees_repo.insert_person(
            session,
            employee=employee,
            manager_staff_id=staff_ids.get((roster.get("email_quan_ly") or "").lower()),
            password_hash=password_hash,
            login_email=login,
        )
        if row["photo"]:
            await session.execute(text("UPDATE employees SET photo=:photo WHERE id=:id"),
                                  {"photo": row["photo"], "id": employee_id})
        await employees_repo.insert_plan(
            session,
            employee_id=employee_id,
            requirement_set_id=row["requirement_set_id"],
            start_date=employee.start_date,
            items=[*row["draft_items"], *([PORTRAIT_TASK] if row["photo"] is None else [])],
        )
        await session.execute(
            text(
                """
                INSERT INTO audit_log (actor_user_id, action, target_type, target_id, payload)
                VALUES (:actor, 'employee_created', 'employee', :target, CAST(:payload AS jsonb))
                """
            ),
            {
                "actor": actor_user_id,
                "target": str(employee_id),
                "payload": json.dumps(
                    {
                        "intake_item_id": str(item_id),
                        "requirement_set_id": str(row["requirement_set_id"]) if row["requirement_set_id"] else None,
                        "flags": sorted(row["flags"]),
                    }
                ),
            },
        )
        await session.execute(
            text(
                """
                UPDATE intake_items
                SET status = 'created', created_employee_id = :employee, cv_text = NULL, profile = NULL, photo = NULL
                WHERE id = :id
                """
            ),
            {"employee": employee_id, "id": item_id},
        )
    return CommitResult(item_id, employee_id, login_email=login or employee.email)
