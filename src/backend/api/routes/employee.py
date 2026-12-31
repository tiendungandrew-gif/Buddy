"""HTTP binding for employee-facing endpoints."""

import asyncio
import logging
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.api.controllers import employee as controller
from backend.api.dependencies import SessionDep
from backend.api.files import source_file_headers
from backend.api.policies import CurrentUser, EmployeeUser, ScopedEmployee
from backend.api.routes._sse import SSE_HEADERS, EventStreamResponse, event_stream, format_event
from backend.config import get_settings, today_local
from backend.db import Session
from backend.domain import Role
from backend.exceptions import InvalidInputError
from backend.models.api import (
    AccessRequestCreate,
    CursorPage,
    EmployeeProfile,
    LearningQuizResultResponse,
    LearningQuizStartResponse,
    LearningQuizSubmit,
    ReadingAcknowledgment,
    SupportQuestion,
    TodayItem,
)
from backend.models.auth import AccessRequest, ChecklistItem, Contact, EvidenceFile, EvidenceSubmission, MemoryNote
from backend.models.schemas import ChatRequest, ChatResponse
from backend.repositories import employees as employees_repo
from backend.repositories import onboarding
from backend.repositories.knowledge import full_text, published_version_filter
from backend.security import injection_reason
from backend.services.credentials.auto import process_document
from backend.services.credentials.checklist import prepare_ocr
from backend.services.intake.portraits import MAX_UPLOAD_BYTES
from backend.services.intake.portraits import normalize as normalize_portrait
from backend.services.notifications.events import notify_employee, subscribe_employee, unsubscribe_employee
from backend.services.plans.assessment import (
    MAX_QUIZ_ATTEMPTS,
    QUIZ_SIZE,
    generate_quiz,
    is_guided_learning,
    relevant_sources,
)
from backend.services.plans.guidance import surface_of

logger = logging.getLogger(__name__)

router = APIRouter(tags=["employee"])

PREVIEW_CONTEXT_CHARS = 500
PREVIEW_MAX_CHARS = 2400


def _source_excerpt(content: str, quote: str | None) -> str:
    if not quote:
        excerpt = content[:PREVIEW_MAX_CHARS]
        return excerpt + ("…" if len(content) > PREVIEW_MAX_CHARS else "")
    position = content.casefold().find(quote.casefold())
    if position < 0:
        return quote[:PREVIEW_MAX_CHARS]
    start = max(0, position - PREVIEW_CONTEXT_CHARS)
    end = min(len(content), position + len(quote) + PREVIEW_CONTEXT_CHARS)
    excerpt = content[start:end][:PREVIEW_MAX_CHARS]
    return ("…" if start else "") + excerpt + ("…" if end < len(content) else "")


@router.get("/me/checklist/{item_id}/source-preview")
async def checklist_source_preview(item_id: UUID, user: EmployeeUser, session: SessionDep) -> dict:
    row = await _checklist_source(session, user.employee_id, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy văn bản nguồn phù hợp")
    return {"document_id": str(row["id"]), "title": row["title"], "version": row["version"],
            "quote": row["quote"], "excerpt": _source_excerpt(row["content"], row["quote"]),
            "has_file": row["has_file"]}


async def _checklist_source(session: SessionDep, employee_id: UUID, item_id: UUID):
    row = (await session.execute(text(f"""
        SELECT d.id, d.title, d.version,
               COALESCE(pi.rationale #>> '{{requirement_source,quote}}',
                        pi.rationale #>> '{{citation,excerpt}}') AS quote,
               string_agg(c.content, CHR(10) ORDER BY c.ord) AS content,
               (SELECT u.markdown FROM knowledge_uploads u WHERE u.document_id=d.id) AS markdown,
               EXISTS (SELECT 1 FROM knowledge_uploads u WHERE u.document_id=d.id) AS has_file
        FROM plan_items pi
        JOIN onboarding_plans op ON op.id=pi.plan_id
        JOIN employees e ON e.id=op.employee_id
        JOIN documents d ON d.id::text=COALESCE(
            pi.rationale #>> '{{requirement_source,document_id}}',
            pi.rationale #>> '{{citation,document_id}}')
        JOIN doc_chunks c ON c.document_id=d.id
        WHERE pi.id=:item_id AND op.employee_id=:employee_id AND op.status='active'
          AND {published_version_filter(':today')}
          AND d.source_organization=:organization
          AND d.effective_from <= :today
          AND (d.effective_to IS NULL OR d.effective_to >= :today)
          AND (NOT (d.scope ? 'position') OR (d.scope->'position') ? e.position)
          AND (NOT (d.scope ? 'department') OR (d.scope->'department') ? e.department)
          AND (NOT (d.scope ? 'branch') OR (d.scope->'branch') ? e.branch)
          AND (NOT (d.scope ? 'contract_type') OR (d.scope->'contract_type') ? e.contract_type)
          AND (NOT (d.scope ? 'level') OR (d.scope->'level') ? COALESCE(e.level,''))
        GROUP BY d.id, pi.rationale
    """), {"item_id": item_id, "employee_id": employee_id,
           "today": today_local(), "organization": get_settings().operational_organization})).mappings().one_or_none()
    if row is None:
        return None
    # Cùng toàn văn với lúc trích bộ yêu cầu (`list_active_documents`), nên câu trích tìm lại được ở đây.
    row = dict(row)
    row["content"] = full_text(row.pop("markdown"), row["content"])
    return row


@router.post("/me/checklist/{item_id}/reading-acknowledgment", response_model=ChecklistItem)
async def acknowledge_reading(
    item_id: UUID, payload: ReadingAcknowledgment, user: EmployeeUser, session: SessionDep,
) -> ChecklistItem:
    item = await onboarding.get_checklist_item(session, user.employee_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy công việc")
    # Cùng quyết định với `ChecklistItem.surface` FE dùng để hiện nút: trước đây gác bằng regex tiêu đề
    # riêng ("Đọc/Xem…"), nên mục "Nhận thẻ nhân viên" hiện bước đọc mà bấm xác nhận thì bị từ chối.
    if surface_of(dict(item)) != "reading":
        raise InvalidInputError("Công việc này không phải nhiệm vụ đọc tài liệu")
    if item["status"] in ("done", "skipped", "blocked"):
        raise InvalidInputError("Công việc không còn nhận xác nhận đọc")
    source = await _checklist_source(session, user.employee_id, item_id)
    if source is None or source["id"] != payload.document_id or source["version"] != payload.version:
        raise InvalidInputError("Tài liệu đã thay đổi. Mở lại bản hiện hành trước khi xác nhận")
    excerpt = _source_excerpt(source["content"], source["quote"])
    receipt = {"reading_receipt": {
        "document_id": str(source["id"]), "title": source["title"], "version": source["version"],
        "excerpt_sha256": sha256(excerpt.encode()).hexdigest(), "progress": 100,
        "acknowledged_at": datetime.now(UTC).isoformat(), "acknowledged_by": str(user.user_id),
    }}
    result = await onboarding.record_reading_acknowledgment(session, user.employee_id, item_id, receipt)
    if result is None:
        raise InvalidInputError("Không thể ghi nhận việc đọc tài liệu")
    notify_employee(user.employee_id, "checklist_updated", {"action": "reading_acknowledged", "item_id": str(item_id)})
    return ChecklistItem.model_validate(dict(result))


async def _learning_sources(session: SessionDep, employee_id: UUID, item: dict) -> list[dict]:
    sources = await relevant_sources(session, employee_id, item)
    cited = await _checklist_source(session, employee_id, item["id"])
    if cited is not None and not injection_reason(str(cited["content"])):
        if not any(str(source["document_id"]) == str(cited["id"]) for source in sources):
            quote = cited["quote"] if cited["quote"] and cited["quote"].casefold() in cited["content"].casefold() else None
            sources.insert(0, {"document_id": cited["id"], "title": cited["title"],
                               "version": cited["version"],
                               "content": _source_excerpt(cited["content"], quote)})
    return sources[:4]


@router.post("/me/checklist/{item_id}/learning-quiz/start", response_model=LearningQuizStartResponse)
async def start_learning_quiz(item_id: UUID, user: EmployeeUser, session: SessionDep) -> LearningQuizStartResponse:
    item = await onboarding.get_checklist_item(session, user.employee_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy công việc")
    if not is_guided_learning(dict(item)):
        raise InvalidInputError("Công việc này không có bài ôn tập")
    if item["status"] in ("done", "skipped", "blocked"):
        raise InvalidInputError("Công việc không còn nhận bài ôn tập")
    existing = await onboarding.get_learning_quiz(session, (user.employee_id, item_id))
    if existing and existing["quiz"] and existing["answer_key"]:
        return LearningQuizStartResponse(status="quiz", quiz=existing["quiz"])
    if item["status"] == "waiting_approval":
        return LearningQuizStartResponse(status="manual_review", item=ChecklistItem.model_validate(dict(item)),
                                         feedback="Người phụ trách đang đánh giá công việc này.")

    sources = await _learning_sources(session, user.employee_id, dict(item))
    try:
        draft = await generate_quiz(dict(item), sources)
    except Exception as cause:
        logger.exception("learning_quiz_generation_failed item_id=%s", item_id)
        raise HTTPException(status_code=503, detail="Chưa tạo được quiz lúc này. Vui lòng thử lại.") from cause
    if len(draft.questions) != QUIZ_SIZE:
        feedback = "Tài liệu hiện chưa đủ nội dung cụ thể để tạo quiz. Đã chuyển người phụ trách đánh giá."
        result = {"learning_quiz_result": {
            "decision": "manual_review", "feedback": feedback,
            "evaluated_at": datetime.now(UTC).isoformat(), "submitted_by": str(user.user_id),
        }}
        updated = await onboarding.record_learning_quiz_result(session, (user.employee_id, item_id), result)
        if updated is None:
            raise InvalidInputError("Công việc đã thay đổi. Vui lòng tải lại.")
        return LearningQuizStartResponse(status="manual_review", feedback=feedback,
                                         item=ChecklistItem.model_validate(dict(updated)))

    quiz_id = uuid4()
    by_id = {str(source["document_id"]): source for source in sources}
    used = {str(question.source_document_id): by_id[str(question.source_document_id)]
            for question in draft.questions}
    public = {"id": str(quiz_id), "questions": [
        {"question": question.question, "choices": question.choices} for question in draft.questions
    ], "sources": [{"document_id": key, "title": source["title"], "version": source["version"]}
                   for key, source in used.items()]}
    private = {"id": str(quiz_id), "answers": [
        {"correct_index": question.correct_index, "explanation": question.explanation,
         "source_document_id": str(question.source_document_id), "source_quote": question.source_quote}
        for question in draft.questions
    ]}
    saved = await onboarding.save_learning_quiz(session, (user.employee_id, item_id), {
        "learning_quiz": public, "learning_quiz_private": private,
    })
    if not saved:
        raise InvalidInputError("Bài quiz đã thay đổi. Vui lòng tải lại.")
    return LearningQuizStartResponse(status="quiz", quiz=public)


@router.post("/me/checklist/{item_id}/learning-quiz/submit", response_model=LearningQuizResultResponse)
async def submit_learning_quiz(
    item_id: UUID, payload: LearningQuizSubmit, user: EmployeeUser, session: SessionDep,
) -> LearningQuizResultResponse:
    item = await onboarding.get_checklist_item(session, user.employee_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy công việc")
    if not is_guided_learning(dict(item)) or item["status"] not in ("pending", "in_progress"):
        raise InvalidInputError("Công việc không còn nhận bài quiz")
    quiz = await onboarding.get_learning_quiz(session, (user.employee_id, item_id))
    answer_key = quiz["answer_key"] if quiz else None
    if not answer_key or answer_key["id"] != str(payload.quiz_id):
        raise InvalidInputError("Bài quiz đã thay đổi. Vui lòng mở lại.")
    if len(answer_key["answers"]) != QUIZ_SIZE or any(not 0 <= answer <= 3 for answer in payload.answers):
        raise InvalidInputError("Cần chọn một đáp án cho mỗi câu hỏi")
    review = [{"question_index": index, "correct": answer == key["correct_index"],
               "correct_index": key["correct_index"], "explanation": key["explanation"],
               "source_quote": key["source_quote"], "source_document_id": key["source_document_id"]}
              for index, (answer, key) in enumerate(zip(payload.answers, answer_key["answers"], strict=True))]
    score = sum(entry["correct"] for entry in review)
    # Sai là mất bộ câu hỏi đó (xem `record_learning_quiz_result`), và hết lượt thì có người kèm —
    # không còn đường thử lại vô hạn trên cùng một bộ đã biết đáp án.
    attempts = int((item["evidence"] or {}).get("learning_quiz_attempts") or 0) + 1
    if score == QUIZ_SIZE:
        decision = "passed"
    elif attempts >= MAX_QUIZ_ATTEMPTS:
        decision = "manual_review"
    else:
        decision = "retry"
    feedback = {
        "passed": f"Đã nắm đủ {QUIZ_SIZE} ý chính.",
        "retry": f"Xem giải thích rồi làm lại với bộ câu hỏi mới. Còn {MAX_QUIZ_ATTEMPTS - attempts} lượt.",
        "manual_review": "Đã hết lượt tự ôn. Công việc được chuyển cho người phụ trách hướng dẫn và đánh giá.",
    }[decision]
    result = {"learning_quiz_attempts": attempts, "learning_quiz_result": {
        "quiz_id": str(payload.quiz_id), "decision": decision, "score": score, "total": QUIZ_SIZE,
        "attempts": attempts, "max_attempts": MAX_QUIZ_ATTEMPTS,
        "review": review, "sources": quiz["quiz"]["sources"], "feedback": feedback,
        "evaluated_at": datetime.now(UTC).isoformat(), "submitted_by": str(user.user_id),
    }}
    updated = await onboarding.record_learning_quiz_result(session, (user.employee_id, item_id), result)
    if updated is None:
        raise InvalidInputError("Công việc đã thay đổi. Vui lòng tải lại.")
    notify_employee(user.employee_id, "checklist_updated", {"action": "quiz_submitted", "item_id": str(item_id)})
    return LearningQuizResultResponse(status=decision, score=score, total=QUIZ_SIZE, review=review,
                                      attempts=attempts, max_attempts=MAX_QUIZ_ATTEMPTS,
                                      item=ChecklistItem.model_validate(dict(updated)))


@router.get("/me/knowledge/documents/{document_id}/file")
async def my_knowledge_source(document_id: UUID, user: EmployeeUser, session: SessionDep) -> Response:
    """Open a cited source only if this employee could retrieve its active chunks."""
    row = (await session.execute(text(f"""
        SELECT u.body,u.content_type,u.filename FROM knowledge_uploads u
        JOIN documents d ON d.id=u.document_id
        JOIN employees e ON e.id=:employee_id
        WHERE d.id=:document_id AND {published_version_filter(':today')}
          AND d.source_organization=:organization
          AND d.effective_from <= :today
          AND (d.effective_to IS NULL OR d.effective_to >= :today)
          AND (NOT (d.scope ? 'position') OR (d.scope->'position') ? e.position)
          AND (NOT (d.scope ? 'department') OR (d.scope->'department') ? e.department)
          AND (NOT (d.scope ? 'branch') OR (d.scope->'branch') ? e.branch)
          AND (NOT (d.scope ? 'contract_type') OR (d.scope->'contract_type') ? e.contract_type)
          AND (NOT (d.scope ? 'level') OR (d.scope->'level') ? COALESCE(e.level,''))
    """), {"employee_id": user.employee_id, "document_id": document_id, "today": today_local(),
            "organization": get_settings().operational_organization})).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nguồn phù hợp")
    return Response(content=bytes(row["body"]), headers=source_file_headers(row["filename"], row["content_type"]))


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, user: EmployeeUser, session: SessionDep) -> ChatResponse:
    """Chat operates only on the authenticated employee's identity and memory."""
    return await controller.chat(session, user, request.message)


@router.post("/me/chat", response_class=EventStreamResponse)
async def chat_sse(request: ChatRequest, user: EmployeeUser, session: SessionDep) -> EventStreamResponse:
    events = controller.stream_chat(session, user, request.message)
    return EventStreamResponse(
        event_stream(events, logger=logger, context=f"employee={user.employee_id}"),
        headers=SSE_HEADERS,
    )


@router.get("/me/chat/history", response_model=CursorPage)
async def chat_history(
    user: EmployeeUser, session: SessionDep, cursor: int | None = Query(default=None, ge=1)
) -> CursorPage:
    return await controller.get_chat_history(session, user, cursor=cursor)


@router.get("/me", response_model=EmployeeProfile)
async def my_profile(user: EmployeeUser, session: SessionDep) -> EmployeeProfile:
    return await controller.get_profile(session, user)


@router.get("/me/today", response_model=list[TodayItem])
async def today(user: EmployeeUser, session: SessionDep) -> list[TodayItem]:
    return await controller.get_today(session, user)


@router.get("/me/notices")
async def my_notices(user: EmployeeUser, session: SessionDep) -> list[dict]:
    return await controller.get_notices(session, user)


@router.get("/me/checklist", response_model=list[ChecklistItem])
async def my_checklist(
    user: EmployeeUser, session: SessionDep, phase: str | None = Query(default=None, max_length=30)
) -> list[ChecklistItem]:
    return await controller.get_checklist(session, user, phase=phase)


@router.get("/me/learning")
async def my_learning(user: EmployeeUser, session: SessionDep) -> dict:
    """Tiến độ học tập: đã học xong phần nào, trả lời đúng bao nhiêu, mục nào cần người kèm."""
    return await controller.get_learning_progress(session, user)


@router.get("/me/checklist/stream", response_class=EventStreamResponse)
async def checklist_stream(user: EmployeeUser, request: Request) -> EventStreamResponse:
    """Kênh Server-Sent Events (SSE) đẩy cập nhật realtime cho Lịch công việc."""
    async def generate_events():
        queue = await subscribe_employee(user.employee_id)
        try:
            last_reminder_id = await _latest_reminder_id(user.employee_id)
            yield format_event("connected", {"status": "ready"})
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=5.0)
                    yield format_event(event["type"], event["payload"])
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    try:
                        current_id = await _latest_reminder_id(user.employee_id)
                    except SQLAlchemyError:
                        logger.warning("reminder_stream_poll_failed employee_id=%s", user.employee_id)
                        yield ": keepalive\n\n"
                        continue
                    if current_id > last_reminder_id:
                        last_reminder_id = current_id
                        yield format_event("checklist_updated", {"action": "reminder_sent"})
                    else:
                        yield ": keepalive\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            pass
        finally:
            await unsubscribe_employee(user.employee_id, queue)

    return EventStreamResponse(generate_events(), headers=SSE_HEADERS)


async def _latest_reminder_id(employee_id: UUID) -> int:
    # ponytail: one DB read per connected client every 5s; use LISTEN/NOTIFY if traffic grows.
    async with Session() as session:
        result = await session.execute(text("""
            SELECT COALESCE(MAX(m.id), 0) FROM messages m
            JOIN threads t ON t.id = m.thread_id
            WHERE t.employee_id = :employee_id AND m.intent = 'reminder'
        """), {"employee_id": employee_id})
        return result.scalar_one()


@router.post("/me/checklist/{item_id}/evidence", response_model=ChecklistItem)
async def submit_evidence(
    item_id: UUID, payload: EvidenceSubmission, user: EmployeeUser, session: SessionDep
) -> ChecklistItem:
    """Nộp minh chứng cho một mục: chuyển sang chờ người phụ trách xác nhận."""
    if payload.files:
        raise InvalidInputError("Tệp minh chứng phải được tải lên, không chỉ gửi tên tệp")
    item = await controller.submit_evidence(session, user, item_id, payload)
    notify_employee(user.employee_id, "checklist_updated", {"action": "evidence_submitted", "item_id": str(item_id)})
    return item


_EVIDENCE_TYPES = {
    "jpg": ("image/jpeg", b"\xff\xd8\xff"),
    "jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    "pdf": ("application/pdf", b"%PDF-"),
}


async def _read_evidence_file(file: UploadFile) -> tuple[UUID, str, str, bytes]:
    filename = (file.filename or "").replace("\\", "/").split("/")[-1].replace("\r", "").replace("\n", "")
    if not filename or len(filename) > 255:
        raise InvalidInputError("Tên tệp minh chứng không hợp lệ")
    kind = _EVIDENCE_TYPES.get(filename.rsplit(".", 1)[-1].lower())
    body = await file.read(10 * 1024 * 1024 + 1)
    if not kind or not body.startswith(kind[1]) or len(body) > 10 * 1024 * 1024:
        raise InvalidInputError("Tệp phải là JPG, PNG hoặc PDF hợp lệ, tối đa 10 MB")
    return uuid4(), filename, kind[0], body


@router.post("/me/checklist/{item_id}/evidence-files", response_model=ChecklistItem)
async def upload_evidence(
    item_id: UUID, user: EmployeeUser, session: SessionDep, background_tasks: BackgroundTasks,
    note: str = Form(default=""), files: list[UploadFile] | None = File(default=None),
) -> ChecklistItem:
    uploads = files or []
    if len(uploads) > 5:
        raise InvalidInputError("Mỗi công việc nhận tối đa 5 tệp")
    saved = [await _read_evidence_file(file) for file in uploads]
    payload = EvidenceSubmission(note=note, files=[
        EvidenceFile(id=file_id, name=name, size=len(body)) for file_id, name, _, body in saved
    ])
    submitted = await controller.submit_evidence(session, user, item_id, payload, saved)
    if saved:
        try:
            result = await prepare_ocr(session, user, item_id)
            if result and result[1] and result[2]:
                background_tasks.add_task(process_document, *result, user, allow_issuer_lookup=False)
        except InvalidInputError:
            logger.info("checklist_ocr_image_not_supported", extra={"item_id": str(item_id)})
        except Exception:
            logger.exception("checklist_ocr_prepare_failed", extra={"item_id": str(item_id)})
    notify_employee(user.employee_id, "checklist_updated", {"action": "evidence_uploaded", "item_id": str(item_id)})
    return submitted


@router.get("/evidence-files/{file_id}")
async def download_evidence(file_id: UUID, user: CurrentUser, session: SessionDep) -> Response:
    if user.role not in (Role.EMPLOYEE, Role.HR):
        raise HTTPException(status_code=403, detail="Không có quyền xem minh chứng")
    row = (await session.execute(text("""
        SELECT f.filename,f.content_type,f.body FROM plan_evidence_files f
        JOIN plan_items pi ON pi.id=f.item_id
        JOIN onboarding_plans op ON op.id=pi.plan_id
        WHERE f.id=:id AND (:is_hr OR op.employee_id=:employee_id)
    """), {"id": file_id, "is_hr": user.role == Role.HR, "employee_id": user.employee_id})).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy minh chứng")
    headers = source_file_headers(row["filename"], row["content_type"])
    headers["Content-Disposition"] = headers["Content-Disposition"].replace("inline", "attachment", 1)
    headers["Cache-Control"] = "no-store"
    return Response(content=bytes(row["body"]), headers=headers)


@router.get("/me/contacts", response_model=list[Contact])
async def my_contacts(user: EmployeeUser, session: SessionDep) -> list[Contact]:
    return await controller.get_contacts(session, user)


@router.get("/me/access-requests", response_model=list[AccessRequest])
async def my_access_requests(user: EmployeeUser, session: SessionDep) -> list[AccessRequest]:
    return await controller.get_access_requests(session, user)


@router.post("/me/checklist/{item_id}/access-request", status_code=201)
async def create_access_request(item_id: UUID, payload: AccessRequestCreate, user: EmployeeUser, session: SessionDep):
    return await controller.create_access_request(session, user, item_id, payload)


@router.post("/me/start")
async def start_onboarding(user: EmployeeUser, session: SessionDep):
    return await onboarding.start_onboarding(session, user.employee_id)


@router.get("/me/photo")
async def my_photo(user: EmployeeUser, session: SessionDep) -> Response:
    return Response(await employees_repo.get_photo(session, user.employee_id), media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store"})


@router.post("/me/checklist/{item_id}/photo", response_model=ChecklistItem)
async def upload_my_photo(item_id: UUID, user: EmployeeUser, session: SessionDep, photo: UploadFile = File(...)) -> ChecklistItem:
    data = await photo.read(MAX_UPLOAD_BYTES + 1)
    item = await onboarding.save_portrait_task(session, user.employee_id, item_id, normalize_portrait(data))
    notify_employee(user.employee_id, "checklist_updated", {"action": "completed", "item_id": str(item_id)})
    return ChecklistItem.model_validate(dict(item))


@router.get("/me/escalations")
async def my_support_questions(user: EmployeeUser, session: SessionDep):
    return await onboarding.list_support_questions(session, user.employee_id)


@router.post("/me/escalations", status_code=201)
async def create_support_question(payload: SupportQuestion, user: EmployeeUser, session: SessionDep):
    return await onboarding.create_support_question(session, user.employee_id, payload.question)


@router.get("/me/memory", response_model=list[MemoryNote])
async def my_memory(user: EmployeeUser, session: SessionDep) -> list[MemoryNote]:
    return await controller.get_memory(session, user)


@router.get("/employees/{employee_id}/checklist", response_model=list[ChecklistItem])
async def employee_checklist(employee_id: UUID, user: ScopedEmployee, session: SessionDep) -> list[ChecklistItem]:
    """`ScopedEmployee` rejects any id other than the caller's own."""
    return await controller.get_checklist(session, user)
