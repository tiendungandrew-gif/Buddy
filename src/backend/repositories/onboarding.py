import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db import unit_of_work
from backend.exceptions import ConflictError, InvalidInputError, NotFoundError

# Một mục lộ trình như FE đọc nó. Ba truy vấn dưới đây trả cùng bộ cột, nên trang "hôm nay",
# lịch công việc và phản hồi sau khi đóng mục không bao giờ lệch nhau về trường.
#   - to_jsonb cho ISO 8601 có chữ T; ::text cho dạng Postgres mà Safari không đọc được.
#   - owner_name: ai xác nhận mục này. NULL = chưa gán, FE hiện "Chưa có người phụ trách".
#   - rationale: {reason, cv_quote?, mode?} — vì sao mục này nằm trong lộ trình của riêng người này.
#   - Khoá đáp án quiz chỉ nằm ở DB; mọi checklist trả về đều loại trường riêng tư đó.
_ITEM_COLUMNS = """
    pi.id, pi.title, pi.description, pi.phase, pi.status,
    to_jsonb(pi.due_at)#>>'{}' AS due_at, pi.verify_by, pi.action_type,
    pi.origin, pi.required, pi.rationale,
    pi.evidence - 'learning_quiz_private' AS evidence,
    EXISTS (SELECT 1 FROM credential_documents cd WHERE cd.checklist_item_id=pi.id) AS credential_review,
    owner.full_name AS owner_name, owner.title AS owner_title,
    COALESCE(pi.due_at < now() AND pi.status NOT IN ('done', 'skipped'), false) AS overdue
"""
_ITEM_SOURCE = """
    FROM onboarding_plans AS op
    JOIN plan_items AS pi ON pi.plan_id = op.id
    LEFT JOIN staff AS owner ON owner.id = pi.owner_staff_id
"""


async def list_checklist(session: AsyncSession, employee_id: UUID):
    """Return only the active plan items belonging to the scoped employee."""
    result = await session.execute(
        text(
            f"""
            SELECT {_ITEM_COLUMNS}
            {_ITEM_SOURCE}
            WHERE op.employee_id = :employee_id
              AND op.status = 'active'
            ORDER BY pi.due_at NULLS LAST, pi.id
            """
        ),
        {"employee_id": employee_id},
    )
    return result.mappings().all()


async def list_memory_notes(session: AsyncSession, employee_id: UUID, *, limit: int = 20):
    """Read memory only inside the authenticated employee namespace."""
    result = await session.execute(
        text(
            """
            SELECT id, kind, content, created_at::text AS created_at
            FROM memory_notes
            WHERE employee_id = :employee_id
              AND (expires_at IS NULL OR expires_at > now())
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"employee_id": employee_id, "limit": limit},
    )
    return result.mappings().all()


async def get_checklist_item(session: AsyncSession, employee_id: UUID, item_id: UUID):
    """One item of the active plan, in the same shape as the list. Scoped, so a foreign id is a miss."""
    result = await session.execute(
        text(
            f"""
            SELECT {_ITEM_COLUMNS}
            {_ITEM_SOURCE}
            WHERE pi.id = :item_id AND op.employee_id = :employee_id AND op.status = 'active'
            """
        ),
        {"employee_id": employee_id, "item_id": item_id},
    )
    return result.mappings().one_or_none()


async def save_portrait_task(session: AsyncSession, employee_id: UUID, item_id: UUID, photo: bytes):
    async with unit_of_work(session):
        result = await session.execute(text("""
            UPDATE plan_items AS pi SET status='done', completed_at=now()
            FROM onboarding_plans AS op
            WHERE pi.id=:item AND pi.plan_id=op.id AND op.employee_id=:employee
              AND op.status='active' AND pi.source_key='employee-photo'
              AND pi.status NOT IN ('done','skipped','blocked')
            RETURNING pi.id
        """), {"item": item_id, "employee": employee_id})
        if result.scalar_one_or_none() is None:
            raise ConflictError("Công việc ảnh thẻ không còn mở")
        await session.execute(text("UPDATE employees SET photo=:photo WHERE id=:employee"),
                              {"photo": photo, "employee": employee_id})
    return await get_checklist_item(session, employee_id, item_id)


async def submit_item_evidence(
    session: AsyncSession, employee_id: UUID, item_id: UUID, evidence: dict[str, Any],
    files: list[tuple[UUID, str, str, bytes]] | None = None,
):
    """Hand an item over for confirmation: the employee has done their part, someone else closes it.

    Chỉ chuyển mục đang MỞ — nộp lại một mục đã xong hay đã bị bỏ thì không ghi gì, để minh chứng
    không ghi đè lên cái người phụ trách đã xác nhận.
    """
    result = await session.execute(
        text(
            """
            UPDATE plan_items AS pi
            SET status='waiting_approval', evidence=:evidence
            FROM onboarding_plans AS op
            WHERE pi.id=:item_id AND pi.plan_id=op.id AND op.employee_id=:employee_id
              AND op.status='active' AND pi.status NOT IN ('done','skipped')
            RETURNING pi.id
            """
        ),
        {"employee_id": employee_id, "item_id": item_id, "evidence": json.dumps(evidence, ensure_ascii=False)},
    )
    if result.mappings().one_or_none() is None:
        return None
    await session.execute(text("DELETE FROM plan_evidence_files WHERE item_id=:item_id"), {"item_id": item_id})
    for file_id, filename, content_type, body in files or []:
        await session.execute(text("""
            INSERT INTO plan_evidence_files(id,item_id,filename,content_type,body)
            VALUES (:id,:item_id,:filename,:content_type,:body)
        """), {"id": file_id, "item_id": item_id, "filename": filename,
               "content_type": content_type, "body": body})
    await session.commit()
    return await get_checklist_item(session, employee_id, item_id)


async def record_reading_acknowledgment(
    session: AsyncSession, employee_id: UUID, item_id: UUID, receipt: dict[str, Any],
):
    """Biên nhận đọc KHÔNG đóng mục: nó mở bài ôn tập từ chính văn bản vừa đọc.

    Trước đây mục tự xác nhận đóng luôn ở đây, nên quiz — cơ chế kiểm duy nhất có nội dung —
    chỉ chạy cho mục KHÔNG có tài liệu, tức đúng lúc không có gì để hỏi.
    """
    result = await session.execute(text("""
        UPDATE plan_items AS pi
        SET status='in_progress',
            evidence=COALESCE(pi.evidence, '{}'::jsonb) || CAST(:receipt AS jsonb)
        FROM onboarding_plans AS op
        WHERE pi.id=:item_id AND pi.plan_id=op.id AND op.employee_id=:employee_id
          AND op.status='active'
          AND pi.status NOT IN ('done','skipped','blocked')
        RETURNING pi.id
    """), {"item_id": item_id, "employee_id": employee_id,
           "receipt": json.dumps(receipt, ensure_ascii=False)})
    if result.mappings().one_or_none() is None:
        return None
    await session.commit()
    return await get_checklist_item(session, employee_id, item_id)


async def get_learning_quiz(session: AsyncSession, task: tuple[UUID, UUID]):
    employee_id, item_id = task
    result = await session.execute(text("""
        SELECT pi.evidence->'learning_quiz' AS quiz,
               pi.evidence->'learning_quiz_private' AS answer_key
        FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        WHERE pi.id=:item_id AND op.employee_id=:employee_id AND op.status='active'
    """), {"item_id": item_id, "employee_id": employee_id})
    return result.mappings().one_or_none()


async def save_learning_quiz(session: AsyncSession, task: tuple[UUID, UUID], quiz: dict[str, Any]):
    employee_id, item_id = task
    result = await session.execute(text("""
        UPDATE plan_items pi SET evidence=COALESCE(pi.evidence, '{}'::jsonb) || CAST(:quiz AS jsonb)
        FROM onboarding_plans op
        WHERE pi.id=:item_id AND pi.plan_id=op.id AND op.employee_id=:employee_id
          AND op.status='active' AND pi.status IN ('pending','in_progress')
          AND NOT (COALESCE(pi.evidence, '{}'::jsonb) ? 'learning_quiz')
        RETURNING pi.id
    """), {"item_id": item_id, "employee_id": employee_id,
           "quiz": json.dumps(quiz, ensure_ascii=False)})
    if result.mappings().one_or_none() is None:
        return False
    await session.commit()
    return True


async def record_learning_quiz_result(
    session: AsyncSession, task: tuple[UUID, UUID], result_payload: dict[str, Any],
):
    """Một lần trả lời sai là bộ câu hỏi đó hết hiệu lực.

    Phần `review` trả về cho người làm có đáp án đúng để học, nên nếu giữ lại bộ cũ thì lần thử
    thứ hai chắc chắn đạt — ép học thành bấm hai lần. Xoá `learning_quiz`/`learning_quiz_private`
    khi `retry` buộc `start_learning_quiz` sinh bộ mới.
    """
    employee_id, item_id = task
    decision = result_payload["learning_quiz_result"]["decision"]
    quiz_id = result_payload["learning_quiz_result"].get("quiz_id")
    result = await session.execute(text("""
        UPDATE plan_items AS pi
        SET status=CASE
                WHEN :decision='retry' THEN 'in_progress'
                WHEN :decision='passed' AND pi.verify_by='self' THEN 'done'
                ELSE 'waiting_approval' END,
            completed_at=CASE WHEN :decision='passed' AND pi.verify_by='self' THEN now() ELSE NULL END,
            evidence=CASE WHEN :decision='retry'
                     THEN (COALESCE(pi.evidence, '{}'::jsonb) - 'learning_quiz' - 'learning_quiz_private')
                     ELSE COALESCE(pi.evidence, '{}'::jsonb) END || CAST(:result_payload AS jsonb)
        FROM onboarding_plans AS op
        WHERE pi.id=:item_id AND pi.plan_id=op.id AND op.employee_id=:employee_id
          AND op.status='active' AND pi.status NOT IN ('done','skipped','blocked')
          AND pi.verify_by IN ('self','approver') AND pi.action_type IN ('check','evidence','upload')
          AND (CAST(:quiz_id AS text) IS NULL OR pi.evidence #>> '{learning_quiz_private,id}' = :quiz_id)
        RETURNING pi.id
    """), {"item_id": item_id, "employee_id": employee_id, "decision": decision,
           "quiz_id": quiz_id, "result_payload": json.dumps(result_payload, ensure_ascii=False)})
    if result.mappings().one_or_none() is None:
        return None
    await session.commit()
    return await get_checklist_item(session, employee_id, item_id)


async def list_today_items(session: AsyncSession, employee_id: UUID):
    """Plan items due today or earlier that the employee has not closed out."""
    result = await session.execute(
        text(
            f"""
            SELECT {_ITEM_COLUMNS}
            {_ITEM_SOURCE}
            WHERE op.employee_id = :employee_id
              AND op.status = 'active'
              AND pi.due_at::date <= CURRENT_DATE
              AND pi.status NOT IN ('done', 'skipped')
            ORDER BY pi.due_at
            """
        ),
        {"employee_id": employee_id},
    )
    return result.mappings().all()


_CONTACT_FIELDS = "s.id, s.full_name, s.title, s.department, s.email, s.phone"


async def list_contacts(session: AsyncSession, employee_id: UUID):
    """Danh bạ của một người mới: quản lý, người hướng dẫn, và người phụ trách các chủ đề.

    Cùng một người có thể giữ nhiều vai (ở bản dev, HR phụ trách mọi chủ đề). `rank` giữ vai
    gần người mới nhất và bỏ các bản trùng, để danh bạ không hiện một người hai lần.
    """
    result = await session.execute(
        text(
            f"""
            WITH people AS (
                SELECT 1 AS rank, 'manager' AS kind, {_CONTACT_FIELDS}
                  FROM employees AS e JOIN staff AS s ON s.id = e.manager_staff_id
                 WHERE e.id = :employee_id
                UNION ALL
                SELECT 2 AS rank, 'mentor' AS kind, {_CONTACT_FIELDS}
                  FROM employees AS e JOIN staff AS s ON s.id = e.mentor_staff_id
                 WHERE e.id = :employee_id
                UNION ALL
                SELECT 3 AS rank, 'topic_owner' AS kind, {_CONTACT_FIELDS}
                  FROM topics AS t JOIN staff AS s ON s.id = t.owner_staff_id
                 WHERE s.is_active
            )
            SELECT kind, id, full_name, title, department, email, phone FROM (
                SELECT DISTINCT ON (id) rank, kind, id, full_name, title, department, email, phone
                  FROM people ORDER BY id, rank
            ) AS unique_people
            ORDER BY rank, full_name
            """
        ),
        {"employee_id": employee_id},
    )
    return result.mappings().all()


async def list_access_requests(session: AsyncSession, employee_id: UUID):
    """Phiếu cần người duyệt của riêng người này — nhân viên xem trạng thái, không quyết định."""
    result = await session.execute(
        text(
            """
            SELECT a.id, a.plan_item_id, a.kind, a.payload, a.status, a.reason,
                   to_jsonb(a.requested_at)#>>'{}' AS requested_at,
                   to_jsonb(a.sla_due_at)#>>'{}' AS sla_due_at,
                   to_jsonb(a.decided_at)#>>'{}' AS decided_at,
                   approver.full_name AS approver_name
            FROM approvals AS a
            LEFT JOIN staff AS approver ON approver.id = a.approver_staff_id
            WHERE a.employee_id = :employee_id
            ORDER BY a.requested_at DESC
            """
        ),
        {"employee_id": employee_id},
    )
    return result.mappings().all()


async def create_access_request(session: AsyncSession, employee_id: UUID, item_id: UUID, payload: dict):
    item = (await session.execute(text("""
        SELECT pi.* FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        WHERE pi.id=:item AND op.employee_id=:employee AND op.status='active' FOR UPDATE OF pi
    """), {"item": item_id, "employee": employee_id})).mappings().one_or_none()
    if not item:
        raise NotFoundError("Không tìm thấy công việc")
    if item["action_type"] != 'form':
        raise InvalidInputError("Công việc này không nhận phiếu cấp quyền")
    existing = (await session.execute(text("""
        SELECT id,status FROM approvals WHERE plan_item_id=:item AND status='pending'
    """), {"item": item_id})).mappings().one_or_none()
    if existing:
        return dict(existing)
    if item["status"] in ('done', 'skipped'):
        raise ConflictError("Công việc đã được chốt")
    row = (await session.execute(text("""
        INSERT INTO approvals(employee_id,plan_item_id,kind,payload,sla_due_at)
        VALUES (:employee,:item,'system_access',CAST(:payload AS jsonb),now()+interval '4 hours')
        RETURNING id,status
    """), {"employee": employee_id, "item": item_id, "payload": json.dumps(payload)})).mappings().one()
    await session.execute(text("UPDATE plan_items SET status='waiting_approval' WHERE id=:id"), {"id": item_id})
    await session.commit()
    return dict(row)


async def start_onboarding(session: AsyncSession, employee_id: UUID):
    row = (await session.execute(text("""
        UPDATE employees SET consent_at=COALESCE(consent_at,now()),
            status=CASE WHEN status='preboarding' THEN 'active' ELSE status END
        WHERE id=:id AND status NOT IN ('paused','terminated') RETURNING id,consent_at,status
    """), {"id": employee_id})).mappings().one_or_none()
    if not row:
        raise ConflictError("Hồ sơ không ở trạng thái có thể bắt đầu onboarding")
    await session.commit()
    return dict(row)


async def list_support_questions(session: AsyncSession, employee_id: UUID):
    rows = await session.execute(text("""
        SELECT id,question,status,answer,created_at,answered_at FROM escalations
        WHERE employee_id=:employee ORDER BY created_at DESC LIMIT 50
    """), {"employee": employee_id})
    return [dict(row) for row in rows.mappings()]


async def create_support_question(session: AsyncSession, employee_id: UUID, question: str):
    await session.execute(text("SELECT id FROM employees WHERE id=:id FOR UPDATE"), {"id": employee_id})
    existing = (await session.execute(text("""
        SELECT id,status FROM escalations WHERE employee_id=:employee AND question=:question
        AND status IN ('open','assigned') LIMIT 1
    """), {"employee": employee_id, "question": question})).mappings().one_or_none()
    if existing:
        return dict(existing)
    row = (await session.execute(text("""
        INSERT INTO escalations(employee_id,question) VALUES (:employee,:question) RETURNING id,status
    """), {"employee": employee_id, "question": question})).mappings().one()
    await session.commit()
    return dict(row)


async def get_item_verify_by(session: AsyncSession, employee_id: UUID, item_id: UUID) -> str | None:
    """Who may close an item, used to tell 'not yours' apart from 'not self-verified'."""
    result = await session.execute(
        text(
            """
            SELECT pi.verify_by
            FROM plan_items AS pi
            JOIN onboarding_plans AS op ON op.id = pi.plan_id
            WHERE pi.id = :item_id AND op.employee_id = :employee_id
            """
        ),
        {"item_id": item_id, "employee_id": employee_id},
    )
    row = result.mappings().one_or_none()
    return row["verify_by"] if row else None
