"""HTTP binding for HR endpoints. The router-level policy gates every path."""

import asyncio
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import text

from backend.api.controllers import hr as controller
from backend.api.controllers import intake as intake_controller
from backend.api.dependencies import SessionDep
from backend.api.files import source_file_headers
from backend.api.policies import CurrentUser, HRUser, require_role
from backend.config import get_settings, today_local
from backend.db import Session
from backend.domain import ApprovalStatus, EmployeeStatus
from backend.exceptions import NotFoundError
from backend.models.api import (
    AccountDeactivation,
    ApprovalDecision,
    ChangesetCreate,
    EmployeeDetail,
    EmployeeSummary,
    EscalationAnswer,
    HRPlanItemCreate,
    HRPlanItemPatch,
    NoticeCreate,
    OnboardingCompletion,
    RequirementApproval,
    RequirementScope,
)
from backend.models.auth import SecurityEvent
from backend.models.intake import CommitRowResult, IntakeBatchCreated, IntakeBatchOut, IntakeItemPatch
from backend.repositories import employees as employees_repository
from backend.repositories import hr as hr_repository
from backend.repositories import knowledge as knowledge_repository
from backend.repositories import requirements as requirements_repository
from backend.services.knowledge import preview as knowledge_preview
from backend.services.knowledge import review as knowledge_review
from backend.services.knowledge.ingest import import_archive, import_document, import_in_background, match_topic
from backend.services.notifications import welcome as welcome_email
from backend.services.plans import sets as requirement_sets
from backend.services.shared import jobs

router = APIRouter(prefix="/hr", tags=["hr"], dependencies=[Depends(require_role("hr"))])
KNOWLEDGE_PAGE_SIZE = 10


@router.get("/session")
async def hr_session(user: CurrentUser) -> dict[str, str]:
    """Protected HR route establishing the role dependency for /hr APIs."""
    return {"user_id": str(user.user_id), "email": user.email, "role": user.role}


@router.get("/security-events", response_model=list[SecurityEvent])
async def security_events(session: SessionDep) -> list[SecurityEvent]:
    return await controller.list_security_events(session)


@router.get("/employees", response_model=list[EmployeeSummary])
async def employees(
    session: SessionDep,
    department: str | None = Query(default=None, max_length=200),
    employee_status: str | None = Query(default=None, alias="status", pattern=EmployeeStatus.pattern()),
    filter: str | None = Query(default=None, max_length=500),
) -> list[EmployeeSummary]:
    return await controller.list_employees(session, department=department, status=employee_status, raw_filter=filter)


@router.get("/employees/{employee_id}", response_model=EmployeeDetail)
async def employee_detail(employee_id: UUID, session: SessionDep) -> EmployeeDetail:
    return await controller.get_employee_detail(session, employee_id)


@router.get("/employees/{employee_id}/photo")
async def employee_photo(employee_id: UUID, session: SessionDep) -> Response:
    return Response(await employees_repository.get_photo(session, employee_id), media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store"})


@router.get("/intake-batches/{batch_id}/items/{item_id}/photo")
async def intake_item_photo(batch_id: UUID, item_id: UUID, session: SessionDep) -> Response:
    row = (await session.execute(text("SELECT photo FROM intake_items WHERE batch_id=:batch AND id=:item"),
                                 {"batch": batch_id, "item": item_id})).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Chưa có ảnh thẻ trong đợt")
    return Response(bytes(row), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.post("/employees/{employee_id}/complete")
async def complete_onboarding(employee_id: UUID, payload: OnboardingCompletion, user: HRUser, session: SessionDep):
    return await hr_repository.complete_onboarding(session, employee_id, user.user_id, payload.reason)


@router.post("/employees/{employee_id}/account/deactivate")
async def deactivate_employee_account(
    employee_id: UUID, payload: AccountDeactivation, user: HRUser, session: SessionDep
) -> dict[str, Any]:
    """Vô hiệu hoá tài khoản đăng nhập của một người mới. Hồ sơ và lộ trình vẫn giữ nguyên."""
    return await controller.deactivate_employee_account(
        session, user, employee_id=employee_id, payload=payload
    )


@router.patch("/plans/{plan_id}/items/{item_id}")
async def patch_plan_item(
    plan_id: UUID, item_id: UUID, payload: HRPlanItemPatch, user: HRUser, session: SessionDep
) -> dict[str, Any]:
    return await controller.patch_plan_item(session, user, plan_id=plan_id, item_id=item_id, payload=payload)


@router.post("/plans/{plan_id}/items", status_code=201)
async def add_plan_item(
    plan_id: UUID, payload: HRPlanItemCreate, user: HRUser, session: SessionDep
) -> dict[str, Any]:
    """Công việc HR thêm tay cho một trường hợp quy trình có sẵn không nói tới."""
    return await controller.add_plan_item(session, user, plan_id=plan_id, payload=payload)


@router.delete("/plans/{plan_id}/items/{item_id}")
async def delete_plan_item(plan_id: UUID, item_id: UUID, user: HRUser, session: SessionDep) -> dict[str, str]:
    """Rút lại một mục HR vừa thêm sai. Mục bắt buộc và mục đã có minh chứng không xoá được."""
    return await controller.delete_plan_item(session, user, plan_id=plan_id, item_id=item_id)


@router.get("/approvals")
async def approvals(
    session: SessionDep,
    approval_status: str = Query(
        default=ApprovalStatus.PENDING.value, alias="status", pattern=ApprovalStatus.pattern()
    ),
) -> list[dict[str, Any]]:
    return await controller.list_approvals(session, approval_status)


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: UUID, payload: ApprovalDecision, user: HRUser, session: SessionDep
) -> dict[str, Any]:
    return await controller.decide_approval(session, user, approval_id=approval_id, payload=payload)


@router.get("/escalations")
async def escalations(session: SessionDep) -> list[dict[str, Any]]:
    return await controller.list_escalations(session)


@router.post("/escalations/{escalation_id}/answer")
async def answer_escalation(escalation_id: UUID, payload: EscalationAnswer, session: SessionDep) -> dict[str, Any]:
    return await controller.answer_escalation(session, escalation_id=escalation_id, payload=payload)


@router.post("/knowledge/changesets", status_code=201)
async def create_changeset(payload: ChangesetCreate, user: HRUser, session: SessionDep) -> dict[str, Any]:
    return await controller.create_changeset(session, user, title=payload.title)


@router.post("/knowledge/changesets/{changeset_id}/publish")
async def publish_changeset(
    changeset_id: UUID, user: HRUser, session: SessionDep, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    result = await controller.publish_changeset(session, changeset_id, user.user_id)
    if get_settings().auto_extract_requirements_enabled:
        background_tasks.add_task(requirement_sets.refresh_common)
    return result


@router.post("/requirement-sets/refresh-common")
async def refresh_common_requirements(user: HRUser) -> dict[str, Any]:
    return await requirement_sets.refresh_common()


@router.post("/requirement-sets/refresh-common-draft", status_code=202)
async def refresh_common_draft(user: HRUser, background_tasks: BackgroundTasks) -> dict[str, Any]:
    return {"status": "running", "job_id": requirement_sets.start_common_job(background_tasks)}


@router.post("/requirement-sets/refresh-department-drafts", status_code=202)
async def refresh_department_drafts(user: HRUser, background_tasks: BackgroundTasks) -> dict[str, Any]:
    return {"status": "running", "job_id": requirement_sets.start_departments_job(background_tasks)}


@router.get("/requirement-sets/refresh-common-draft/{job_id}")
async def refresh_common_draft_status(job_id: UUID, user: HRUser) -> dict[str, Any]:
    result = requirement_sets.common_job_status(str(job_id))
    if result is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ trích xuất; hãy chạy lại")
    return result


@router.get("/requirement-sets/latest-draft")
async def latest_common_draft(session: SessionDep) -> dict[str, Any]:
    row = (await session.execute(text("""
        SELECT id, name, position, department, contract_type
        FROM requirement_sets
        WHERE position IS NULL AND department IS NULL AND contract_type IS NULL
          AND is_active = false AND name LIKE 'Đề xuất yêu cầu chung (AI%'
        ORDER BY created_at DESC, version DESC LIMIT 1
    """))).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Chưa có đề xuất AI đã lưu")
    items = await employees_repository.list_requirements(session, row["id"])
    return {"name": row["name"], "position": row["position"],
            "department": row["department"], "contract_type": row["contract_type"],
            "as_of": today_local().isoformat(), "documents": list({
                item["source_document_id"]: {"id": item["source_document_id"],
                                             "title": item["source_document_title"]}
                for item in items if item["source_document_id"]
            }.values()), "items": items, "rejected": []}


@router.get("/requirement-sets")
async def requirement_set_list(session: SessionDep) -> list[dict[str, Any]]:
    return await requirements_repository.list_sets(session)



@router.patch("/requirement-sets/{set_id}/active")
async def change_requirement_set_status(
    set_id: UUID, user: HRUser, session: SessionDep, active: bool = Body(embed=True)
) -> dict[str, Any]:
    return await requirement_sets.set_active(session, set_id=set_id, active=active, reviewer=user.email)


@router.get("/knowledge/changesets/{changeset_id}")
async def get_changeset(changeset_id: UUID, session: SessionDep) -> dict[str, Any]:
    changeset = (await session.execute(text("""
        SELECT id,title,status,created_at,published_at FROM changesets WHERE id=:id
    """), {"id": changeset_id})).mappings().one_or_none()
    if changeset is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy đợt cập nhật")
    documents = (await session.execute(text("""
        SELECT id,title,version,status FROM documents
        WHERE changeset_id=:id AND source_organization=:organization
        ORDER BY created_at,id
    """), {"id": changeset_id, "organization": get_settings().operational_organization})).mappings().all()
    return {**dict(changeset), "documents": [dict(row) for row in documents]}


@router.get("/knowledge/documents")
async def knowledge_documents(
    session: SessionDep,
    page: int = Query(default=1, ge=1),
    q: str = Query(default="", max_length=200),
    topic: str = Query(default="", max_length=200),
) -> dict[str, Any]:
    organization = get_settings().operational_organization
    params = {"organization": organization, "query": q.strip().lower(), "topic": topic}
    total = (await session.execute(text("""
        SELECT count(*) FROM documents d JOIN topics t ON t.key=d.topic_key
        WHERE d.source_organization=:organization
          AND (:topic='' OR d.topic_key=:topic)
          AND (:query='' OR strpos(lower(d.title || ' ' || t.name), :query)>0)
    """), params)).scalar_one()
    current_page = min(page, max(1, (total + KNOWLEDGE_PAGE_SIZE - 1) // KNOWLEDGE_PAGE_SIZE))
    rows = (await session.execute(text("""
        SELECT d.id,d.changeset_id,d.title,d.topic_key,t.name AS topic,d.version,
               d.effective_from,d.status,d.source_uri,d.created_at,
               (SELECT count(*) FROM doc_chunks c WHERE c.document_id=d.id) AS chunks
        FROM documents d JOIN topics t ON t.key=d.topic_key
        WHERE d.source_organization=:organization
          AND (:topic='' OR d.topic_key=:topic)
          AND (:query='' OR strpos(lower(d.title || ' ' || t.name), :query)>0)
        ORDER BY d.created_at DESC,d.id DESC LIMIT :limit OFFSET :offset
    """), {**params, "limit": KNOWLEDGE_PAGE_SIZE,
           "offset": (current_page - 1) * KNOWLEDGE_PAGE_SIZE})).mappings().all()
    summary = (await session.execute(text("""
        SELECT count(*) FILTER (WHERE status='staging') AS staging_count,
               count(*) FILTER (WHERE status='staging' AND changeset_id IS NOT NULL) AS pending_count,
               array_agg(DISTINCT changeset_id) FILTER (
                   WHERE status='staging' AND changeset_id IS NOT NULL
               ) AS pending_changeset_ids
        FROM documents WHERE source_organization=:organization
    """), {"organization": organization})).mappings().one()
    topics = (await session.execute(text("""
        SELECT t.key,t.name,count(d.id) AS document_count
        FROM topics t LEFT JOIN documents d
          ON d.topic_key=t.key AND d.source_organization=:organization
        GROUP BY t.key,t.name ORDER BY t.name
    """), {"organization": organization})).mappings().all()
    return {"organization": organization, "documents": [dict(row) for row in rows],
            "topics": [dict(row) for row in topics], "page": current_page,
            "page_size": KNOWLEDGE_PAGE_SIZE, "total": total,
            "staging_count": summary["staging_count"],
            "pending_count": summary["pending_count"],
            "pending_changeset_ids": summary["pending_changeset_ids"] or []}


def _scope(position: str | None, department: str | None) -> dict[str, list[str]]:
    """Phạm vi áp dụng, theo hai khoá mà Excel tuyển dụng mang theo. Để trống = áp dụng mọi người."""
    return {
        key: [value.strip()]
        for key, value in (("position", position), ("department", department))
        if value and value.strip()
    }


@router.post("/knowledge/preview")
async def preview_knowledge_file(user: HRUser, file: UploadFile = File(...)) -> dict[str, Any]:
    """Đọc thử một tệp để điền sẵn tên và chủ đề. Không ghi gì: HR vẫn sửa rồi mới nhập."""
    data = await file.read(get_settings().intake_max_file_bytes + 1)
    return await knowledge_preview.inspect(file.filename or "", data)


_IMPORT_FAILURE = "Không nhập được tài liệu này; kiểm tra log backend rồi thử lại."


@router.post("/knowledge/changesets/{changeset_id}/documents", status_code=202)
async def upload_knowledge_document(
    changeset_id: UUID, user: HRUser, background_tasks: BackgroundTasks,
    file: UploadFile = File(...), title: str = Form(...), topic_key: str = Form(...),
    version: str = Form(...), effective_from: date = Form(...),
    source_organization: str = Form(...), source_uri: str | None = Form(default=None),
    position: str | None = Form(default=None), department: str | None = Form(default=None),
    synthetic: bool = Form(default=False),
) -> dict[str, Any]:
    """Nhận tệp rồi trả lời ngay; trích xuất + embedding chạy nền, hỏi `/knowledge/import-jobs/{id}`."""
    data = await file.read(get_settings().intake_max_file_bytes + 1)
    job_id = jobs.start(background_tasks, lambda: import_in_background(
        import_document, changeset_id=changeset_id, filename=file.filename or "", data=data,
        title=title, topic_key=topic_key, version=version,
        effective_from=effective_from, source_organization=source_organization,
        source_uri=source_uri, actor_user_id=user.user_id,
        scope=_scope(position, department), synthetic=synthetic,
    ), failure=_IMPORT_FAILURE)
    return {"status": "running", "job_id": job_id}


@router.post("/knowledge/changesets/{changeset_id}/archives", status_code=202)
async def upload_knowledge_archive(
    changeset_id: UUID, user: HRUser, background_tasks: BackgroundTasks,
    file: UploadFile = File(...), topic_key: str = Form(...),
    version: str = Form(...), effective_from: date = Form(...),
    source_organization: str = Form(...), source_uri: str | None = Form(default=None),
    position: str | None = Form(default=None), department: str | None = Form(default=None),
    synthetic: bool = Form(default=False),
) -> dict[str, Any]:
    data = await file.read(get_settings().intake_max_file_bytes + 1)
    job_id = jobs.start(background_tasks, lambda: import_in_background(
        import_archive, changeset_id=changeset_id, filename=file.filename or "", data=data,
        topic_key=topic_key, version=version, effective_from=effective_from,
        source_organization=source_organization, source_uri=source_uri,
        actor_user_id=user.user_id, scope=_scope(position, department), synthetic=synthetic,
    ), failure=_IMPORT_FAILURE)
    return {"status": "running", "job_id": job_id}


@router.get("/knowledge/import-jobs/{job_id}")
async def knowledge_import_status(job_id: UUID, user: HRUser) -> dict[str, Any]:
    result = jobs.status(str(job_id))
    if result is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ nhập; có thể máy chủ vừa khởi động lại, hãy nhập lại tệp")
    return result


@router.get("/knowledge/documents/{document_id}/content")
async def knowledge_document_content(document_id: UUID, user: HRUser, session: SessionDep) -> dict[str, Any]:
    """Bản đã trích xuất của một tài liệu, cho HR xem ngay trong trang.

    Có Markdown trung gian thì trả nó (bước 5 của luồng nhập PDF: số trang, tiêu đề, cách đọc từng trang
    — đúng thứ đã đem chia đoạn); tài liệu cũ thì trả chunk nối lại. Không phải tệp gốc: PDF scan hay
    DOCX thì trình duyệt không mở được, mà lệch giữa hai bên chính là dấu hiệu trích xuất lỗi.
    """
    document = await knowledge_repository.get_document_text(session, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu")
    markdown = document.pop("markdown")
    return {**document, "content": markdown or document["content"]}


@router.get("/knowledge/documents/{document_id}/diff")
async def knowledge_document_diff(document_id: UUID, user: HRUser, session: SessionDep) -> dict[str, Any]:
    """So bản này với bản nó thay thế. Tài liệu mới thì `previous` rỗng, không phải lỗi."""
    document = await knowledge_repository.get_document_text(session, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu")
    previous = await knowledge_repository.get_previous_version(session, document_id)
    if previous is None:
        return {"previous": None, "diff": None}
    return {
        "previous": {key: previous[key] for key in ("document_id", "version", "status", "effective_from")},
        "diff": knowledge_review.diff_documents(
            knowledge_repository.full_text(previous["markdown"], previous["content"]),
            knowledge_repository.full_text(document["markdown"], document["content"]),
        ),
    }


@router.get("/knowledge/next-version")
async def knowledge_next_version(
    user: HRUser, session: SessionDep, title: str = Query(...), topic_key: str = Query(...),
    position: str | None = Query(default=None), department: str | None = Query(default=None),
    source_uri: str | None = Query(default=None),
) -> dict[str, Any]:
    """Gợi ý số phiên bản khi tài liệu này đã có bản cũ. Chỉ gợi ý: HR vẫn sửa được ô đó.

    `topic_key` nhận đúng thứ HR gõ trong form (tên tiếng Việt), rồi khớp bằng cùng luật của
    `resolve_topic` lúc nhập. Chủ đề chưa có nghĩa là chưa thể có bản cũ nào.
    """
    _, existing_topic = await match_topic(session, topic_key)
    if existing_topic is None:
        return {"previous": None, "version": "1"}
    latest = await knowledge_repository.latest_version_of(
        session, title=title, topic_key=existing_topic, scope=_scope(position, department),
        source_uri=source_uri,
    )
    return {
        "previous": latest and {key: latest[key] for key in ("version", "status", "effective_from")},
        "version": knowledge_review.next_version(
            latest and latest["version"], version_count=(latest or {}).get("version_count", 0)
        ),
    }


@router.get("/knowledge/documents/{document_id}/file")
async def download_knowledge_source(document_id: UUID, session: SessionDep) -> Response:
    row = (await session.execute(text("""
        SELECT u.filename,u.content_type,u.body FROM knowledge_uploads u
        JOIN documents d ON d.id=u.document_id
        WHERE u.document_id=:id AND d.source_organization=:organization
    """), {"id": document_id, "organization": get_settings().operational_organization})).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp gốc")
    return Response(content=bytes(row["body"]), headers=source_file_headers(row["filename"], row["content_type"]))


@router.post("/requirement-sets/extract")
async def extract_requirement_set(payload: RequirementScope, user: HRUser, session: SessionDep) -> dict[str, Any]:
    """Đề xuất bộ yêu cầu từ tài liệu đã phát hành. Không ghi DB: HR đọc câu trích rồi mới duyệt."""
    return await requirement_sets.propose(
        session, name=payload.name, position=payload.position,
        department=payload.department, contract_type=payload.contract_type,
    )


@router.post("/requirement-sets", status_code=201)
async def load_requirement_set(payload: RequirementApproval, user: HRUser, session: SessionDep) -> dict[str, Any]:
    """Nạp bộ HR vừa duyệt. Mọi câu trích được kiểm LẠI trên đúng tài liệu nguồn trước khi ghi."""
    return await requirement_sets.approve(
        session, name=payload.name, position=payload.position, department=payload.department,
        contract_type=payload.contract_type, as_of=payload.as_of, items=payload.items,
        reviewer=user.email,
    )


@router.post("/notices", status_code=201)
async def create_notice(payload: NoticeCreate, user: HRUser, session: SessionDep) -> dict[str, Any]:
    return await controller.create_notice(session, user, payload)


@router.get("/readiness")
async def readiness(session: SessionDep, on_date: date | None = Query(default=None, alias="date")) -> dict[str, Any]:
    return await controller.readiness(session, on_date)


# ---- Nhập lô Excel + CV (PRD M2) ----


async def _read(upload: UploadFile) -> intake_controller.UploadedFile:
    """Read at most limit+1 bytes: the controller rejects oversize files without holding them whole."""
    data = await upload.read(get_settings().intake_max_file_bytes + 1)
    return intake_controller.UploadedFile(filename=upload.filename or "", data=data)


@router.post("/intake-batches", response_model=IntakeBatchCreated, status_code=202)
async def create_intake_batch(
    user: HRUser,
    session: SessionDep,
    background: BackgroundTasks,
    roster: UploadFile = File(...),
    cvs: list[UploadFile] | None = File(default=None),
) -> IntakeBatchCreated:
    batch_id = await intake_controller.create_batch(
        session, user, roster=await _read(roster), cvs=[await _read(cv) for cv in cvs or []],
    )
    background.add_task(intake_controller.process_batch, batch_id)
    return IntakeBatchCreated(batch_id=batch_id)


@router.get("/intake-batches/{batch_id}", response_model=IntakeBatchOut)
async def intake_batch(batch_id: UUID, session: SessionDep) -> IntakeBatchOut:
    return await intake_controller.get_batch(session, batch_id)


@router.patch("/intake-batches/{batch_id}/items/{item_id}", response_model=IntakeBatchOut)
async def patch_intake_item(
    batch_id: UUID, item_id: UUID, payload: IntakeItemPatch, session: SessionDep, background: BackgroundTasks
) -> IntakeBatchOut:
    if await intake_controller.patch_item(session, batch_id, item_id, payload):
        background.add_task(intake_controller.process_batch, batch_id)
    return await intake_controller.get_batch(session, batch_id)


@router.post("/intake-batches/{batch_id}/commit", response_model=list[CommitRowResult])
async def commit_intake_batch(batch_id: UUID, user: HRUser, session: SessionDep) -> list[CommitRowResult]:
    results = await intake_controller.commit_batch(session, user, batch_id)
    semaphore = asyncio.Semaphore(5)

    async def send_one(result: CommitRowResult) -> None:
        async with semaphore, Session() as mail_session:
            status, error, _ = await welcome_email.send_for_item(
                mail_session, batch_id=batch_id, item_id=result.item_id,
                initial_password=result.initial_password,
            )
            result.email_status, result.email_error = status, error

    await asyncio.gather(*(send_one(result) for result in results if result.status == "created"))
    return results


@router.post("/intake-batches/{batch_id}/items/{item_id}/welcome-email")
async def retry_welcome_email(batch_id: UUID, item_id: UUID, user: HRUser, session: SessionDep) -> dict[str, str | None]:
    status, error, new_password = await welcome_email.send_for_item(session, batch_id=batch_id, item_id=item_id)
    return {"email_status": status, "email_error": error, "initial_password": new_password}


@router.post("/intake-batches/{batch_id}/reprocess")
async def reprocess_intake_batch(batch_id: UUID, session: SessionDep, background: BackgroundTasks) -> dict[str, int]:
    released = await intake_controller.reprocess(session, batch_id)
    background.add_task(intake_controller.process_batch, batch_id)
    return {"released": released}
