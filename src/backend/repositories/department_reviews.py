"""Department review handoff, scoped to the employee and the reviewer's department."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.exceptions import ConflictError, ForbiddenError, InvalidInputError, NotFoundError
from backend.repositories.onboarding import get_checklist_item
from backend.services.plans.guidance import needs_department_review


async def submit(session: AsyncSession, employee_id: UUID, item_id: UUID, note: str):
    row = (await session.execute(text("""
        SELECT pi.*  -- đủ cột cho surface_of (mô tả, topic, rationale…), không thì gác cửa lệch với FE
        FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        WHERE pi.id=:item_id AND op.employee_id=:employee_id AND op.status='active'
        FOR UPDATE OF pi
    """), {"item_id": item_id, "employee_id": employee_id})).mappings().one_or_none()
    if row is None:
        raise NotFoundError("Không tìm thấy công việc")
    if not needs_department_review(row):
        raise InvalidInputError("Công việc này không dùng bước đánh giá của khoa")
    if row["status"] not in ("pending", "in_progress"):
        raise ConflictError("Công việc đã được gửi hoặc hoàn thành")
    evidence = dict(row["evidence"] or {})
    previous = evidence.get("department_review")
    if previous and previous.get("decision"):
        evidence.setdefault("department_review_history", []).append(previous)
    evidence["department_review"] = {
        "requested_at": datetime.now(UTC).isoformat(),
        "note": note.strip(),
        "decision": None,
        "feedback_text": None,
        "audio_file_id": None,
        "reviewed_at": None,
        "reviewed_by": None,
        "reviewer_name": None,
    }
    await session.execute(text("""
        UPDATE plan_items SET status='waiting_approval', completed_at=NULL, completed_by=NULL,
            evidence=CAST(:evidence AS jsonb) WHERE id=:item_id
    """), {"item_id": item_id, "evidence": json.dumps(evidence, ensure_ascii=False)})
    await session.commit()
    return await get_checklist_item(session, employee_id, item_id)


async def list_pending(session: AsyncSession, reviewer_id: UUID):
    rows = (await session.execute(text("""
        SELECT pi.id, pi.title, pi.description, pi.evidence->'department_review' AS review,
               e.department, es.full_name AS employee_name
        FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        JOIN employees e ON e.id=op.employee_id JOIN staff es ON es.id=e.staff_id
        JOIN users ru ON ru.id=:reviewer_id AND ru.role='approver' AND ru.is_active
        JOIN staff rs ON rs.id=ru.staff_id AND rs.is_active AND rs.department=e.department
        WHERE op.status='active' AND pi.status='waiting_approval'
          AND pi.evidence ? 'department_review'
          AND pi.evidence #>> '{department_review,decision}' IS NULL
        ORDER BY pi.evidence #>> '{department_review,requested_at}', pi.id
    """), {"reviewer_id": reviewer_id})).mappings().all()
    return [dict(row) for row in rows]


async def decide(
    session: AsyncSession, reviewer_id: UUID, item_id: UUID, decision: str,
    feedback_text: str, audio: tuple[str, bytes] | None,
):
    if decision not in ("approved", "needs_changes"):
        raise InvalidInputError("Kết quả đánh giá không hợp lệ")
    if not feedback_text.strip() and audio is None:
        raise InvalidInputError("Cần nhận xét bằng chữ hoặc ghi âm")
    row = (await session.execute(text("""
        SELECT pi.*, rs.full_name AS reviewer_name
        FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        JOIN employees e ON e.id=op.employee_id
        JOIN users ru ON ru.id=:reviewer_id AND ru.role='approver' AND ru.is_active
        JOIN staff rs ON rs.id=ru.staff_id AND rs.is_active AND rs.department=e.department
        WHERE pi.id=:item_id AND op.status='active'
        FOR UPDATE OF pi
    """), {"reviewer_id": reviewer_id, "item_id": item_id})).mappings().one_or_none()
    if row is None:
        raise ForbiddenError("Không có quyền đánh giá công việc của khoa này")
    if not needs_department_review(row):
        raise InvalidInputError("Công việc này không dùng bước đánh giá của khoa")
    review = (row["evidence"] or {}).get("department_review")
    if row["status"] != "waiting_approval" or not review or review.get("decision"):
        raise ConflictError("Công việc không còn chờ đánh giá")
    file_id = None
    if audio:
        content_type, body = audio
        file_id = uuid4()
        await session.execute(text("""
            INSERT INTO plan_evidence_files(id,item_id,filename,content_type,body)
            VALUES (:id,:item_id,:filename,:content_type,:body)
        """), {"id": file_id, "item_id": item_id, "filename": f"nhan-xet-{file_id}.{'webm' if content_type == 'audio/webm' else 'mp4' if content_type == 'audio/mp4' else 'ogg'}",
               "content_type": content_type, "body": body})
    updated = dict(row["evidence"])
    updated["department_review"] = {
        **review, "decision": decision, "feedback_text": feedback_text.strip(),
        "audio_file_id": str(file_id) if file_id else None,
        "reviewed_at": datetime.now(UTC).isoformat(), "reviewed_by": str(reviewer_id),
        "reviewer_name": row["reviewer_name"],
    }
    await session.execute(text("""
        UPDATE plan_items SET status=:status, completed_at=CASE WHEN :status='done' THEN now() ELSE NULL END,
            completed_by=CASE WHEN :status='done' THEN :reviewer_id ELSE NULL END,
            evidence=CAST(:evidence AS jsonb)
        WHERE id=:item_id
    """), {"item_id": item_id, "status": "done" if decision == "approved" else "pending",
           "reviewer_id": reviewer_id, "evidence": json.dumps(updated, ensure_ascii=False)})
    await session.execute(text("""
        INSERT INTO audit_log(actor_user_id,action,target_type,target_id,payload)
        VALUES (:actor,'department_review_decided','plan_item',:target,CAST(:payload AS jsonb))
    """), {"actor": reviewer_id, "target": str(item_id),
           "payload": json.dumps({"decision": decision, "audio_file_id": str(file_id) if file_id else None}, ensure_ascii=False)})
    await session.commit()
    return updated["department_review"]


async def audio_for(session: AsyncSession, user_id: UUID, employee_id: UUID | None, item_id: UUID):
    row = (await session.execute(text("""
        SELECT f.content_type, f.body
        FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        JOIN employees e ON e.id=op.employee_id
        JOIN users ru ON ru.id=:user_id
        JOIN staff rs ON rs.id=ru.staff_id
        JOIN plan_evidence_files f ON f.item_id=pi.id
            AND f.id=(pi.evidence #>> '{department_review,audio_file_id}')::uuid
        WHERE pi.id=:item_id AND op.status='active'
          AND ((ru.role='employee' AND op.employee_id=:employee_id)
               OR (ru.role='approver' AND ru.is_active AND rs.is_active AND rs.department=e.department))
    """), {"user_id": user_id, "employee_id": employee_id, "item_id": item_id})).mappings().one_or_none()
    if row is None:
        raise NotFoundError("Không tìm thấy ghi âm phản hồi")
    return row
