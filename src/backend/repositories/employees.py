"""Employee records and onboarding-plan provisioning."""

import json
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.exceptions import NotFoundError
from backend.models.api import EmployeeCreate


async def get_profile(session: AsyncSession, employee_id: UUID):
    """Profile of one employee, preferring the login email over the staff record."""
    result = await session.execute(
        text(
            """
            SELECT e.id, s.full_name, COALESCE(u.email, s.email) AS email,
                   e.position, e.department, e.branch, e.contract_type,
                   e.start_date, e.shift, e.status, e.consent_at, e.photo IS NOT NULL AS has_photo,
                   manager.full_name AS manager_name, mentor.full_name AS mentor_name
            FROM employees AS e
            JOIN staff AS s ON s.id = e.staff_id
            LEFT JOIN users AS u ON u.staff_id = s.id
            LEFT JOIN staff AS manager ON manager.id = e.manager_staff_id
            LEFT JOIN staff AS mentor ON mentor.id = e.mentor_staff_id
            WHERE e.id = :employee_id
            """
        ),
        {"employee_id": employee_id},
    )
    return result.mappings().one_or_none()


async def get_photo(session: AsyncSession, employee_id: UUID, *, department: str | None = None) -> bytes:
    photo = (await session.execute(text("""
        SELECT photo FROM employees
        WHERE id = :id AND (CAST(:department AS text) IS NULL OR department = :department)
    """), {"id": employee_id, "department": department})).scalar_one_or_none()
    if photo is None:
        raise NotFoundError("Chưa có ảnh thẻ")
    return bytes(photo)


async def list_notices(session: AsyncSession, employee_id: UUID) -> list[dict]:
    result = await session.execute(text("""
        SELECT n.id,n.title,n.body,n.priority,n.authority,n.effective_from,n.expires_at
        FROM notices n JOIN employees e ON e.id=:employee_id
        WHERE n.confirmed_at IS NOT NULL AND n.effective_from <= now() AND n.expires_at > now()
          AND (NOT (n.scope ? 'department') OR (n.scope->'department') ? e.department)
        ORDER BY n.effective_from DESC LIMIT 20
    """), {"employee_id": employee_id})
    return [dict(row) for row in result.mappings().all()]


async def list_summaries(
    session: AsyncSession, *, department: str | None = None, status: str | None = None
) -> list[dict]:
    """HR roster with onboarding completion and overdue counts folded in."""
    result = await session.execute(
        text(
            """
            SELECT e.id, s.full_name, e.position, e.department, e.start_date, e.status,
                   e.photo IS NOT NULL AS has_photo,
                   COALESCE(round(100.0 * count(*) FILTER (WHERE pi.status IN ('done', 'skipped'))
                            / NULLIF(count(pi.id), 0), 1), 0) AS completion_percent,
                   count(*) FILTER (WHERE pi.due_at < now()
                            AND pi.status NOT IN ('done', 'skipped'))::int AS overdue_count
            FROM employees AS e
            JOIN staff AS s ON s.id = e.staff_id
            LEFT JOIN onboarding_plans AS op ON op.employee_id = e.id AND op.status = 'active'
            LEFT JOIN plan_items AS pi ON pi.plan_id = op.id
            WHERE (CAST(:department AS text) IS NULL OR e.department = :department)
              AND (CAST(:status AS text) IS NULL OR e.status = :status)
            GROUP BY e.id, s.full_name
            ORDER BY e.start_date
            """
        ),
        {"department": department, "status": status},
    )
    return [dict(row) for row in result.mappings().all()]


async def get_detail(session: AsyncSession, employee_id: UUID, *, department: str | None = None):
    """Employee record joined with the active plan, if any.

    `department` khác NULL thì hồ sơ ngoài khoa đó KHÔNG tồn tại với người gọi. Lọc trong `WHERE`
    chứ không kiểm ở controller: `employee_id` đến từ URL, nên một lớp kiểm tra bỏ sót là một
    hồ sơ khoa khác đọc được (xem `routes/department.py`).
    """
    result = await session.execute(
        text(
            """
            SELECT e.id, s.full_name, s.email, u.email::text AS login_email,
                   u.is_active AS account_active, u.last_login_at,
                   e.position, e.department, e.branch, e.contract_type, e.start_date, e.shift, e.status,
                   e.photo IS NOT NULL AS has_photo,
                   op.id AS plan_id, op.revision
            FROM employees AS e
            JOIN staff AS s ON s.id = e.staff_id
            LEFT JOIN users AS u ON u.staff_id = s.id AND u.role = 'employee'
            LEFT JOIN onboarding_plans AS op ON op.employee_id = e.id AND op.status = 'active'
            WHERE e.id = :employee_id
              AND (CAST(:department AS text) IS NULL OR e.department = :department)
            """
        ),
        {"employee_id": employee_id, "department": department},
    )
    return result.mappings().one_or_none()


async def list_starting_on(session: AsyncSession, target_date, *, department: str | None = None) -> list[dict]:
    """Readiness view: everyone starting on a date, with their open plan items."""
    result = await session.execute(
        text(
            """
            SELECT e.id, s.full_name, e.start_date, e.status,
                   count(pi.id) FILTER (WHERE pi.status NOT IN ('done', 'skipped'))::int AS open_items
            FROM employees AS e
            JOIN staff AS s ON s.id = e.staff_id
            LEFT JOIN onboarding_plans AS op ON op.employee_id = e.id AND op.status = 'active'
            LEFT JOIN plan_items AS pi ON pi.plan_id = op.id
            WHERE e.start_date = :target
              AND (CAST(:department AS text) IS NULL OR e.department = :department)
            GROUP BY e.id, s.full_name
            ORDER BY s.full_name
            """
        ),
        {"target": target_date, "department": department},
    )
    return [dict(row) for row in result.mappings().all()]


# Which active sets apply to one person: NULL columns act as wildcards (PRD US-05 AC5).
_MATCHES = """is_active
              AND (position IS NULL OR lower(position) = lower(:position))
              AND (department IS NULL OR lower(department) = lower(:department))
              AND (contract_type IS NULL OR contract_type = :contract_type)"""
_SPECIFICITY = """((position IS NOT NULL)::int + (department IS NOT NULL)::int
                      + (contract_type IS NOT NULL)::int)"""


async def best_matching_requirement_set(session: AsyncSession, *, position: str, department: str, contract_type: str):
    """Most specific active requirement set: the one a plan is filed under."""
    result = await session.execute(
        text(
            f"""
            SELECT id,
                   position IS NOT NULL AS position_specific,
                   department IS NOT NULL AS department_specific
            FROM requirement_sets
            WHERE {_MATCHES}
            ORDER BY {_SPECIFICITY} DESC, version DESC
            LIMIT 1
            """
        ),
        {"position": position, "department": department, "contract_type": contract_type},
    )
    return result.mappings().one_or_none()



async def requirement_set_names(session: AsyncSession, set_ids: set[UUID]) -> dict[UUID, str]:
    result = await session.execute(
        text("SELECT id, name || ' v' || version FROM requirement_sets WHERE id = ANY(:ids)"), {"ids": list(set_ids)}
    )
    return {row[0]: row[1] for row in result.all()}


async def list_requirements(session: AsyncSession, set_id: UUID) -> list[dict]:
    result = await session.execute(
        text(
            """
            SELECT key, title, description, phase, offset_days, deadline_event, verify_by, weight, owner_role,
                   accepts_prior_cert, topic_key, sort_order,
                   source_document_id, source_document_title, source_quote
            FROM requirement_items WHERE set_id = :set_id ORDER BY sort_order, key
            """
        ),
        {"set_id": set_id},
    )
    return [dict(row) for row in result.mappings().all()]


async def matching_requirements(
    session: AsyncSession, set_id: UUID, *, position: str, department: str, contract_type: str
) -> list[dict]:
    """The chosen set's items, then those of every other active set that matches the same person.

    A khoa/vị trí set adds to the common floor instead of replacing it. Most specific set
    first, so when two sets carry the same obligation (same key, title, or quote from the
    same document) the specific one is kept.
    """
    result = await session.execute(
        text(
            f"""
            SELECT i.key, i.title, i.description, i.phase, i.offset_days, i.deadline_event, i.verify_by,
                   i.weight, i.owner_role, i.accepts_prior_cert, i.topic_key, i.sort_order,
                   i.source_document_id, i.source_document_title, i.source_quote
            FROM requirement_items i JOIN requirement_sets s ON s.id = i.set_id
            WHERE s.id = :set_id OR s.id IN (SELECT id FROM requirement_sets WHERE {_MATCHES})
            ORDER BY s.id = :set_id DESC, {_SPECIFICITY} DESC, s.version DESC, i.sort_order, i.key
            """
        ),
        {"set_id": set_id, "position": position, "department": department, "contract_type": contract_type},
    )
    items, seen = [], set()
    for row in result.mappings():
        marks = {("key", row["key"]), ("title", row["title"].casefold())}
        if row["source_quote"]:
            marks.add(("quote", row["source_document_id"], row["source_quote"]))
        if marks & seen:
            continue
        seen |= marks
        items.append(dict(row))
    return items


async def insert_person(
    session: AsyncSession,
    *,
    employee: EmployeeCreate,
    manager_staff_id: UUID | None,
    password_hash: str,
    login_email: str | None = None,
) -> tuple[UUID, UUID]:
    """staff → login → employee. Opens no transaction: the caller owns it.

    Login là email công vụ do `provision_login_email` cấp; email cá nhân giữ ở
    staff để liên lạc và nhận welcome mail. `login_email` là override cho caller khác.
    """
    result = await session.execute(
        text("INSERT INTO staff (full_name, email) VALUES (:name, :email) RETURNING id"),
        {"name": employee.full_name, "email": employee.email},
    )
    staff_id = result.scalar_one()
    await session.execute(
        text(
            """
            INSERT INTO users (staff_id, email, password_hash, role, must_change_password)
            VALUES (:staff_id, :email, :password_hash, 'employee', true)
            """
        ),
        {"staff_id": staff_id, "email": login_email or employee.email, "password_hash": password_hash},
    )
    result = await session.execute(
        text(
            """
            INSERT INTO employees (staff_id, position, department, branch, contract_type,
                                   start_date, shift, manager_staff_id)
            VALUES (:staff_id, :position, :department, :branch, :contract_type,
                    :start_date, :shift, :manager_staff_id)
            RETURNING id
            """
        ),
        {
            "staff_id": staff_id,
            **employee.model_dump(exclude={"full_name", "email", "manager_staff_id"}),
            "manager_staff_id": manager_staff_id,
        },
    )
    return staff_id, result.scalar_one()


async def insert_plan(
    session: AsyncSession, *, employee_id: UUID, requirement_set_id: UUID | None, start_date, items: list[dict]
) -> UUID:
    """Open the active plan and write the approved draft items. Opens no transaction.

    `required`, `verify_by` and `origin` are taken as the coverage check set them; the
    CHECK constraints on plan_items reject an agent item that claims to be mandatory.
    """
    result = await session.execute(
        text(
            """
            INSERT INTO onboarding_plans (employee_id, requirement_set_id, status)
            VALUES (:employee, :set_id, 'active')
            RETURNING id
            """
        ),
        {"employee": employee_id, "set_id": requirement_set_id},
    )
    plan_id = result.scalar_one()
    await session.execute(
        text(
            """
            INSERT INTO plan_items (plan_id, source_key, origin, title, description, phase, due_at,
                                    verify_by, action_type, required, weight, topic_key, rationale)
            SELECT :plan, x.source_key, x.origin, x.title, x.description, x.phase,
                   (CAST(:start_date AS date) + x.offset_days)::timestamptz,
                   x.verify_by, x.action_type, x.required, x.weight, x.topic_key, x.rationale
            FROM jsonb_to_recordset(CAST(:items AS jsonb)) AS x(
                source_key text, origin text, title text, description text, phase text,
                offset_days int, deadline_event text, verify_by text, action_type text, required boolean, weight int, topic_key text,
                rationale jsonb)
            """
        ),
        {"plan": plan_id, "start_date": start_date, "items": json.dumps(items, default=str)},
    )
    return plan_id
