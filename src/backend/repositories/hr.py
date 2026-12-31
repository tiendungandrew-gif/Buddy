"""HR workflow: approvals, escalations, knowledge changesets and notices."""

import json
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.exceptions import ConflictError, InvalidInputError
from backend.services.plans.guidance import needs_department_review

# Whitelisted so the UPDATE below can never interpolate a caller-supplied column name.
PATCHABLE_PLAN_ITEM_FIELDS = frozenset(
    {"due_at", "owner_staff_id", "status", "title", "description", "completed_at", "completed_by"}
)
# Chữ của một mục: tiêu đề và mô tả. `plan_guidance.surface_of` suy khu thực hiện từ hai trường
# này, nên sửa chúng là đổi widget người mới thấy — có luật riêng ở dưới.
PLAN_ITEM_TEXT_FIELDS = frozenset({"title", "description"})


async def patch_plan_item(
    session: AsyncSession, *, plan_id: UUID, item_id: UUID, changes: dict, actor_user_id: UUID,
    reason: str | None = None,
) -> dict | None:
    """Update the given plan item and record the change in the audit log."""
    unknown = set(changes) - PATCHABLE_PLAN_ITEM_FIELDS
    if unknown:
        raise ValueError(f"Không thể cập nhật trường: {sorted(unknown)}")

    item = (await session.execute(text("""
        SELECT pi.* FROM plan_items pi JOIN onboarding_plans op ON op.id=pi.plan_id
        WHERE pi.id=:item AND pi.plan_id=:plan AND op.status='active' FOR UPDATE OF pi
    """), {"item": item_id, "plan": plan_id})).mappings().one_or_none()
    if not item:
        return None
    text_edits = PLAN_ITEM_TEXT_FIELDS & set(changes)
    # Cùng luật với màn hình duyệt lô (`controllers/intake._hr_edit`): tiêu đề mục phủ yêu cầu
    # bắt buộc là tiêu đề chuẩn của bộ yêu cầu — đổi nó là đứt liên kết `source_key` mà không ai
    # thấy. Mô tả thì sửa được, vì đó là chỗ viết thêm cho riêng người này.
    if "title" in changes and item["origin"] == "requirement":
        raise ConflictError("Mục yêu cầu bắt buộc giữ tiêu đề chuẩn; chỉ sửa được mô tả, hạn và người phụ trách")
    # Mục đã chốt thì chữ của nó là hồ sơ của một lần xác nhận — không viết lại sau khi đã ký.
    if text_edits and item["status"] in ("done", "skipped"):
        raise ConflictError("Công việc đã chốt; mở lại trạng thái trước khi sửa tiêu đề hoặc mô tả")
    if item["source_key"] == "employee-photo" and changes.get("status") in ("done", "skipped"):
        raise ConflictError("Công việc ảnh thẻ chỉ hoàn thành khi nhân viên tải ảnh vào hồ sơ")
    if "status" in changes and needs_department_review(item):
        raise ConflictError("Công việc thực hành do người phụ trách khoa đánh giá")
    if changes.get("status") == "skipped" and item["required"]:
        raise ConflictError("Không được bỏ qua công việc bắt buộc")
    if changes.get("status") in ("done", "skipped"):
        if item["action_type"] == "form":
            raise ConflictError("Duyệt phiếu cấp quyền trong hàng đợi phê duyệt")
        if not (reason or "").strip() and item["status"] != "waiting_approval":
            raise InvalidInputError("Cần ghi căn cứ xác nhận hoặc lý do bỏ qua")
    if "status" in changes and changes["status"] != "done":
        changes.update(completed_at=None, completed_by=None)
    if reason:
        await session.execute(text("""
            UPDATE plan_items SET evidence=COALESCE(evidence,'{}'::jsonb) || jsonb_build_object('review_note',CAST(:reason AS text))
            WHERE id=:id
        """), {"id": item_id, "reason": reason})

    assignments = ", ".join(f"{field} = :{field}" for field in changes)
    result = await session.execute(
        text(
            f"""
            UPDATE plan_items SET {assignments}
            WHERE plan_id = :plan_id AND id = :item_id
            RETURNING id, title, description, due_at::text AS due_at, owner_staff_id, status, verify_by
            """  # noqa: S608 - column names come from PATCHABLE_PLAN_ITEM_FIELDS, values stay bound
        ),
        {**changes, "plan_id": plan_id, "item_id": item_id},
    )
    row = result.mappings().one_or_none()
    if not row:
        return None
    await session.execute(
        text(
            """
            INSERT INTO audit_log (actor_user_id, action, target_type, target_id, payload)
            VALUES (:actor, 'plan_item_updated', 'plan_item', :target, CAST(:payload AS jsonb))
            """
        ),
        {
            "actor": actor_user_id,
            "target": str(item_id),
            "payload": json.dumps({**{key: str(value) for key, value in changes.items()}, "reason": reason}),
        },
    )
    await session.commit()
    return dict(row)


async def add_plan_item(
    session: AsyncSession, *, plan_id: UUID, values: dict, actor_user_id: UUID, reason: str,
) -> dict | None:
    """Chèn một công việc HR tự thêm vào lộ trình đang chạy (ONB-03).

    `origin='hr'` và `source_key=NULL`: mục này không phủ yêu cầu bắt buộc nào, nên nó không
    chiếm chỗ của một mục trong bộ yêu cầu (`plan_items_source_idx`) và không làm sai độ phủ.
    """
    plan = (await session.execute(text("""
        SELECT id FROM onboarding_plans WHERE id=:plan AND status='active'
    """), {"plan": plan_id})).scalar_one_or_none()
    if plan is None:
        return None
    row = (await session.execute(text("""
        INSERT INTO plan_items (plan_id, origin, title, description, phase, due_at, owner_staff_id,
                                verify_by, action_type, required, topic_key, rationale)
        VALUES (:plan, 'hr', :title, :description, :phase, :due_at, :owner_staff_id,
                :verify_by, :action_type, :required, :topic_key, CAST(:rationale AS jsonb))
        RETURNING id, title, description, due_at::text AS due_at, owner_staff_id, status, verify_by
    """), {**values, "plan": plan_id,
           "rationale": json.dumps({"reason": reason}, ensure_ascii=False)})).mappings().one()
    await session.execute(text("""
        INSERT INTO audit_log (actor_user_id, action, target_type, target_id, payload)
        VALUES (:actor, 'plan_item_added', 'plan_item', :target, CAST(:payload AS jsonb))
    """), {"actor": actor_user_id, "target": str(row["id"]),
           "payload": json.dumps({**{key: str(value) for key, value in values.items()},
                                  "plan_id": str(plan_id), "reason": reason}, ensure_ascii=False)})
    await session.commit()
    return dict(row)


async def delete_plan_item(
    session: AsyncSession, *, plan_id: UUID, item_id: UUID, actor_user_id: UUID,
) -> bool:
    """Rút lại một mục HR vừa thêm sai. Chỉ mục của HR, chưa ai làm gì trên nó.

    Mục của bộ yêu cầu và của agent không xoá được ở đây: bỏ một nghĩa vụ bắt buộc đi qua luồng
    ngoại lệ chính sách, còn mục agent thì đóng bằng `status='skipped'`. Mục đã có minh chứng,
    đã có phiếu, hay đã gắn hồ sơ giấy tờ cũng không xoá — minh chứng không biến mất im lặng.
    """
    deleted = (await session.execute(text("""
        DELETE FROM plan_items AS pi
        USING onboarding_plans AS op
        WHERE pi.id=:item AND pi.plan_id=:plan AND op.id=pi.plan_id AND op.status='active'
          AND pi.origin='hr' AND pi.status='pending' AND pi.evidence IS NULL
          AND NOT EXISTS (SELECT 1 FROM credential_documents cd WHERE cd.checklist_item_id=pi.id)
        RETURNING pi.id
    """), {"item": item_id, "plan": plan_id})).scalar_one_or_none()
    if deleted is None:
        return False
    await session.execute(text("""
        INSERT INTO audit_log (actor_user_id, action, target_type, target_id, payload)
        VALUES (:actor, 'plan_item_deleted', 'plan_item', :target, CAST(:payload AS jsonb))
    """), {"actor": actor_user_id, "target": str(item_id), "payload": json.dumps({"plan_id": str(plan_id)})})
    await session.commit()
    return True


async def list_approvals(
    session: AsyncSession, status: str, *, department: str | None = None,
    kinds: tuple[str, ...] | None = None,
) -> list[dict]:
    """Phiếu chờ duyệt. `department`/`kinds` khác None thì chỉ trả phần trong phạm vi người gọi.

    Trưởng khoa không thấy `policy_exception`: ngoại lệ chính sách là việc của HR, và một phiếu
    nhìn thấy được là một phiếu bấm duyệt được (xem `routes/department.py`).
    """
    result = await session.execute(
        text(
            """
            SELECT a.id, a.employee_id, a.kind, a.payload, a.requested_at, a.sla_due_at, a.status,
                   s.full_name, e.position, e.department
            FROM approvals AS a
            JOIN employees AS e ON e.id = a.employee_id
            JOIN staff AS s ON s.id = e.staff_id
            WHERE a.status = :status
              AND (CAST(:department AS text) IS NULL OR e.department = :department)
              AND (CAST(:kinds AS text[]) IS NULL OR a.kind = ANY(CAST(:kinds AS text[])))
            ORDER BY a.sla_due_at
            """
        ),
        {"status": status, "department": department, "kinds": list(kinds) if kinds else None},
    )
    return [dict(row) for row in result.mappings().all()]


async def decide_approval(
    session: AsyncSession, *, approval_id: UUID, status: str, reason: str | None, actor_user_id: UUID,
    department: str | None = None, kinds: tuple[str, ...] | None = None,
) -> dict | None:
    """Decide a pending approval; returns None if it was already decided.

    `department`/`kinds` đi vào chính câu `UPDATE`, không kiểm ở controller: `approval_id` đến từ
    URL, nên phiếu ngoài phạm vi phải trượt mệnh đề `WHERE` chứ không dựa vào một lớp kiểm tra.
    """
    result = await session.execute(
        text(
            """
            UPDATE approvals AS a
            SET status = :status, reason = :reason, decided_at = now(),
                approver_staff_id = (SELECT staff_id FROM users WHERE id = :actor)
            WHERE a.id = :id AND a.status = 'pending'
              AND (CAST(:kinds AS text[]) IS NULL OR a.kind = ANY(CAST(:kinds AS text[])))
              AND (CAST(:department AS text) IS NULL
                   OR EXISTS (SELECT 1 FROM employees AS e
                              WHERE e.id = a.employee_id AND e.department = :department))
            RETURNING a.id, a.status, a.reason, a.decided_at, a.plan_item_id
            """
        ),
        {"id": approval_id, "actor": actor_user_id, "status": status, "reason": reason,
         "department": department, "kinds": list(kinds) if kinds else None},
    )
    row = result.mappings().one_or_none()
    if not row:
        return None
    if row["plan_item_id"]:
        await session.execute(text("""
            UPDATE plan_items SET status=:status,
                completed_at=CASE WHEN :status='done' THEN now() ELSE NULL END,
                completed_by=CASE WHEN :status='done' THEN CAST(:actor AS uuid) ELSE NULL END
            WHERE id=:item
        """), {"item": row["plan_item_id"], "actor": actor_user_id,
               "status": "done" if status == "approved" else "pending"})
    await session.execute(text("""
        INSERT INTO audit_log(actor_user_id,action,target_type,target_id,payload)
        VALUES (:actor,'approval_decided','approval',:id,CAST(:payload AS jsonb))
    """), {"actor": actor_user_id, "id": str(approval_id),
           "payload": json.dumps({"status": status, "reason": reason})})
    await session.commit()
    return dict(row)


async def pending_approval(session: AsyncSession, approval_id: UUID) -> dict | None:
    row = await session.execute(text("""
        SELECT id,kind,plan_item_id FROM approvals WHERE id=:id AND status='pending' FOR UPDATE
    """), {"id": approval_id})
    found = row.mappings().one_or_none()
    return dict(found) if found else None


async def replay_approval_decision(
    session: AsyncSession, *, approval_id: UUID, status: str, reason: str | None, actor_user_id: UUID
) -> dict | None:
    """Recover a graph replay after the DB commit succeeded but checkpoint writing failed."""
    row = await session.execute(text("""
        SELECT id,kind,status,reason,decided_at,plan_item_id FROM approvals
        WHERE id=:id AND status=:status AND reason IS NOT DISTINCT FROM :reason
          AND approver_staff_id=(SELECT staff_id FROM users WHERE id=:actor)
    """), {"id": approval_id, "status": status, "reason": reason, "actor": actor_user_id})
    found = row.mappings().one_or_none()
    return dict(found) if found else None


async def complete_onboarding(session: AsyncSession, employee_id: UUID, actor_user_id: UUID, reason: str):
    plan = (await session.execute(text("""
        SELECT id FROM onboarding_plans WHERE employee_id=:employee AND status='active' FOR UPDATE
    """), {"employee": employee_id})).scalar_one_or_none()
    if not plan:
        raise ConflictError("Nhân viên chưa có lộ trình")
    items = (await session.execute(text("SELECT status FROM plan_items WHERE plan_id=:id FOR UPDATE"),
                                   {"id": plan})).scalars().all()
    if not items or any(status not in ('done', 'skipped') for status in items):
        raise ConflictError("Cần hoàn tất các công việc trước khi chốt onboarding")
    pending = (await session.execute(text("SELECT count(*) FROM approvals WHERE employee_id=:id AND status='pending'"),
                                     {"id": employee_id})).scalar_one()
    if pending:
        raise ConflictError("Nhân viên còn phiếu chờ phê duyệt")
    row = (await session.execute(text("""
        UPDATE employees SET status='completed' WHERE id=:id AND consent_at IS NOT NULL
          AND status IN ('preboarding','active','completed') RETURNING id,status
    """), {"id": employee_id})).mappings().one_or_none()
    if not row:
        raise ConflictError("Nhân viên chưa xác nhận bắt đầu hoặc hồ sơ đã tạm dừng")
    await session.execute(text("""
        INSERT INTO audit_log(actor_user_id,action,target_type,target_id,payload)
        VALUES (:actor,'onboarding_completed','employee',:id,CAST(:payload AS jsonb))
    """), {"actor": actor_user_id, "id": str(employee_id), "payload": json.dumps({"reason": reason})})
    await session.commit()
    return dict(row)


async def list_open_escalations(session: AsyncSession) -> list[dict]:
    result = await session.execute(
        text(
            """
            SELECT x.id, x.employee_id, x.question, x.topic_key, x.sensitivity, x.status, x.created_at,
                   s.full_name, e.position, e.department
            FROM escalations AS x
            JOIN employees AS e ON e.id = x.employee_id
            JOIN staff AS s ON s.id = e.staff_id
            WHERE x.status IN ('open', 'assigned') ORDER BY x.created_at
            """
        )
    )
    return [dict(row) for row in result.mappings().all()]


async def answer_escalation(session: AsyncSession, *, escalation_id: UUID, answer: str) -> dict | None:
    """Answer an open escalation; returns None if it was already answered."""
    result = await session.execute(
        text(
            """
            UPDATE escalations
            SET answer = :answer, added_to_kb = false, status = 'answered', answered_at = now()
            WHERE id = :id AND status IN ('open', 'assigned')
            RETURNING id, status, answer, added_to_kb
            """
        ),
        {"id": escalation_id, "answer": answer},
    )
    row = result.mappings().one_or_none()
    if not row:
        return None
    await session.commit()
    return dict(row)


async def create_changeset(session: AsyncSession, *, title: str, actor_user_id: UUID) -> dict:
    result = await session.execute(
        text(
            """
            INSERT INTO changesets (title, created_by) VALUES (:title, :actor)
            RETURNING id, title, status, created_at
            """
        ),
        {"title": title, "actor": actor_user_id},
    )
    row = dict(result.mappings().one())
    await session.commit()
    return row


async def count_staged_documents(session: AsyncSession, changeset_id: UUID) -> int:
    result = await session.execute(
        text("SELECT count(*) FROM documents WHERE changeset_id = :id AND status = 'staging'"),
        {"id": changeset_id},
    )
    return result.scalar_one()


async def publish_changeset(session: AsyncSession, changeset_id: UUID, actor_user_id: UUID) -> dict | None:
    """Activate a changeset and supersede the documents it replaces.

    Superseded rows remain available to date-aware readers until the replacement
    becomes effective; status records publication lineage, not date eligibility.

    The statements share SQLAlchemy's implicit transaction and commit
    together; an error before the commit leaves the changeset untouched.
    """
    result = await session.execute(
        text(
            """
            UPDATE changesets SET status = 'active', published_at = now()
            WHERE id = :id AND status IN ('draft', 'processing')
            RETURNING id, status, published_at
            """
        ),
        {"id": changeset_id},
    )
    row = result.mappings().one_or_none()
    if not row:
        return None
    published = dict(row)
    await session.execute(
        text(
            """
            UPDATE documents AS old SET status = 'superseded',
                superseded_by = (SELECT newer.id FROM documents newer
                                 WHERE newer.changeset_id = :id AND newer.status = 'staging'
                                   AND newer.topic_key = old.topic_key AND newer.scope = old.scope
                                   AND newer.title = old.title
                                   AND newer.source_organization = old.source_organization
                                   AND newer.source_uri IS NOT DISTINCT FROM old.source_uri
                                 ORDER BY newer.effective_from DESC, newer.created_at DESC LIMIT 1)
            WHERE old.status = 'active'
              AND EXISTS (SELECT 1 FROM documents newer
                          WHERE newer.changeset_id = :id AND newer.status = 'staging'
                            AND newer.topic_key = old.topic_key AND newer.scope = old.scope
                            AND newer.title = old.title
                            AND newer.source_organization = old.source_organization
                            AND newer.source_uri IS NOT DISTINCT FROM old.source_uri)
            """
        ),
        {"id": changeset_id},
    )
    activated = await session.execute(
        text("UPDATE documents SET status = 'active' WHERE changeset_id = :id AND status = 'staging'"),
        {"id": changeset_id},
    )
    # Một đợt giờ có thể mang nhiều tài liệu, nên trả về số đã kích hoạt: HR cần biết phát hành
    # bao nhiêu, không chỉ biết "xong".
    published["published"] = activated.rowcount
    # Đợt đã phát hành thì các chủ đề của nó không còn "đang cập nhật".
    await session.execute(
        text("UPDATE topic_flags SET state = 'ok', note = NULL, set_at = now() WHERE changeset_id = :id"),
        {"id": changeset_id},
    )
    await session.execute(text("""
        INSERT INTO audit_log(actor_user_id,actor_kind,action,target_type,target_id,payload)
        VALUES (:actor,'user','knowledge_changeset_published','changeset',:target,'{}'::jsonb)
    """), {"actor": actor_user_id, "target": str(changeset_id)})
    await session.commit()
    return published


async def create_notice(
    session: AsyncSession,
    *,
    title: str,
    body: str,
    priority: str,
    topic_key: str | None,
    scope: dict,
    authority: str,
    effective_from: datetime,
    expires_at: datetime,
    actor_user_id: UUID,
) -> dict | None:
    """Publish a notice authored by the acting HR user; None if they have no staff record."""
    result = await session.execute(
        text(
            """
            INSERT INTO notices (title, body, priority, topic_key, scope, author_staff_id,
                                 authority, effective_from, expires_at, confirmed_at)
            SELECT :title, :body, :priority, :topic, CAST(:scope AS jsonb), staff_id,
                   :authority, :effective_from, :expires, now()
            FROM users WHERE id = :user
            RETURNING id, title, body, priority, topic_key, effective_from, expires_at, confirmed_at
            """
        ),
        {
            "title": title,
            "body": body,
            "priority": priority,
            "topic": topic_key,
            "scope": json.dumps(scope),
            "authority": authority,
            "effective_from": effective_from,
            "expires": expires_at,
            "user": actor_user_id,
        },
    )
    row = result.mappings().one_or_none()
    if not row:
        return None
    await session.commit()
    return dict(row)


async def deactivate_employee_account(
    session: AsyncSession, *, employee_id: UUID, actor_user_id: UUID, reason: str,
) -> dict | None:
    """Vô hiệu hoá tài khoản đăng nhập của một người mới. Hồ sơ onboarding và lộ trình vẫn giữ.

    Không `DELETE FROM users`: mười bảng trỏ vào `users.id` bằng khoá ngoại NO ACTION
    (`plan_items.completed_by`, `audit_log.actor_user_id`, `documents.uploaded_by`, …), nên xoá
    dòng đó sẽ hoặc bị chặn, hoặc phải bỏ dấu vết ai đã làm việc gì. `is_active=false` đã là cơ
    chế chặn đăng nhập sẵn có — `users.get_user_by_email` lọc `AND u.is_active = true`.

    ponytail: người đang có phiên vẫn dùng được token cũ tới khi hết hạn (7 ngày) vì
    `middleware.resolve_principal` chỉ giải mã JWT, không hỏi DB. Cần cắt ngay thì thêm một lượt
    đọc `users.is_active` trong `policies.current_principal` — đổi cả đường xác thực nên tách việc.
    """
    row = (await session.execute(text("""
        UPDATE users AS u SET is_active = false
        FROM employees AS e
        WHERE e.id = :employee AND u.staff_id = e.staff_id AND u.role = 'employee' AND u.is_active
        RETURNING u.id, u.email::text AS login_email
    """), {"employee": employee_id})).mappings().one_or_none()
    if row is None:
        return None
    await session.execute(text("""
        INSERT INTO audit_log (actor_user_id, action, target_type, target_id, payload)
        VALUES (:actor, 'employee_account_deactivated', 'employee', :target, CAST(:payload AS jsonb))
    """), {"actor": actor_user_id, "target": str(employee_id),
           "payload": json.dumps({"user_id": str(row["id"]), "login_email": row["login_email"],
                                  "reason": reason}, ensure_ascii=False)})
    await session.commit()
    return dict(row)
