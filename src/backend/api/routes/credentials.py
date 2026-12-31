"""Private credential workflow. All writes serialize, version-check and audit in one transaction."""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import text

from backend.api.dependencies import SessionDep
from backend.api.middleware import PRINCIPAL_KEY
from backend.config import get_settings
from backend.domain import Role
from backend.exceptions import ConflictError, ForbiddenError, InvalidInputError, UnauthenticatedError
from backend.models.auth import AuthenticatedUser
from backend.models.credentials import (
    ConfirmExtraction,
    CreateDocument,
    LookupRequest,
    ManualResult,
    ProfessionalDecision,
    ProfileUpdate,
    Versioned,
)
from backend.repositories import credentials as repo
from backend.services.credentials.auto import process_document
from backend.services.credentials.checklist import prepare_ocr
from backend.services.credentials.images import MAX_BYTES, inspect_image, recognize
from backend.services.credentials.llm_extract import extract_with_llm
from backend.services.credentials.rules import compare, extract_fields, fingerprint
from backend.services.credentials.sources import (
    SOURCES,
    AuthorizedOfficialApiAdapter,
    ManualLookupAdapter,
    MockLookupAdapter,
    PublicPortalCascadeAdapter,
    recommend_source,
    source_by_id,
    validate_source_url,
)

router = APIRouter(prefix="/credentials", tags=["credentials"])
IdempotencyKey = Annotated[UUID, Header(alias="Idempotency-Key")]


async def credential_user(request: Request, response: Response, session: SessionDep):
    # Intentionally never consult DEV_BYPASS_AUTH or a client-supplied employee/role.
    response.headers["Cache-Control"] = "no-store"
    user = getattr(request.state, PRINCIPAL_KEY, None)
    if user is None:
        raise UnauthenticatedError
    if user.role not in Role.values():
        raise ForbiddenError
    valid = await repo.one(session, """SELECT u.id FROM users u
        LEFT JOIN employees e ON e.staff_id=u.staff_id
        WHERE u.id=:id AND u.is_active AND u.role=:role
        AND (:reviewer OR e.id=:employee)""", id=user.user_id, role=user.role,
                           reviewer=user.role in ("hr", "approver"), employee=user.employee_id)
    if not valid:
        raise UnauthenticatedError
    return user


User = Annotated[AuthenticatedUser, Depends(credential_user)]


def require_hr(user):
    if user.role != "hr":
        raise ForbiddenError("Chỉ HR được thực hiện thao tác này")


def require_approver(user):
    if user.role != "approver":
        raise ForbiddenError("Chỉ người phụ trách chuyên môn hoặc người được ủy quyền mới được quyết định")


def require_employee(user):
    if user.role != "employee":
        raise ForbiddenError("Nhân viên chỉ được xử lý ảnh giấy tờ của chính mình")


def require_image_reviewer(user):
    if user.role not in (Role.EMPLOYEE, Role.HR):
        raise ForbiddenError("Chỉ nhân viên hoặc HR được đọc và xác nhận thông tin trên ảnh")


async def begin_write(session, user, key, document_id, operation, payload):
    # Authorize before returning an idempotent replay.
    await repo.document(session, document_id, user)
    digest, replay = await repo.replay(session, user, key, f"{document_id}:{operation}", payload)
    if replay is not None:
        return None, digest, replay
    doc = await repo.document(session, document_id, user, lock=True)
    if doc["revision"] != payload["expected_revision"]:
        raise ConflictError("Hồ sơ đã thay đổi. Tải lại trước khi tiếp tục")
    return doc, digest, None


async def add_comparison_record(session, doc, user, extract, lookup):
    """Create an immutable three-way comparison tied to exact input versions."""
    source = lookup["payload"]
    profile = await repo.profile(session, doc["employee_id"])
    result = compare(extract["payload"]["fields"],
                     {**source.get("fields", {}), "license_status": source["license_status"]},
                     profile, source["outcome"])
    result.update({"version_id": doc["state"]["version_id"], "extraction_id": str(extract["id"]),
                   "lookup_id": str(lookup["id"]), "employee_snapshot": profile,
                   "profile_hash": fingerprint(profile), "is_simulation": doc["is_simulation"],
                   "license_status": source["license_status"], "lookup_outcome": source["outcome"]})
    comparison_id = await repo.add_record(session, doc, user, "COMPARISON", result)
    return comparison_id, result


@router.get("/sources")
async def sources(user: User):
    settings = get_settings()
    result = []
    for registered in SOURCES:
        source = registered.copy()
        if source["id"] == "authorized-official-api" and settings.credential_official_api_permission_confirmed:
            try:
                source = source_by_id(source["id"], simulation=False, production=settings.app_env == "production")
            except (ForbiddenError, InvalidInputError):
                pass
        source["enabled"] = source["enabled"] and not (
            source["mode"] in {"MOCK", "EXPERIMENTAL_PUBLIC_LOOKUP"} and settings.app_env == "production"
        )
        result.append(source)
    return result


@router.get("/session")
async def session_identity(user: User):
    return {"email": user.email, "role": user.role, "employee_id": user.employee_id,
            "credential_llm_enabled": get_settings().credential_llm_enabled}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"authenticated": False}


@router.get("/employees")
async def employees(user: User, session: SessionDep):
    require_hr(user)
    return await repo.all_rows(session, """SELECT e.id,s.full_name,e.position,e.department FROM employees e
        JOIN staff s ON s.id=e.staff_id ORDER BY s.full_name LIMIT 500""")


@router.get("/profile/{employee_id}")
async def employee_profile(employee_id: UUID, user: User, session: SessionDep):
    if user.role not in ("hr", "approver") and employee_id != user.employee_id:
        raise ForbiddenError
    return await repo.profile(session, employee_id)


@router.put("/profile/{employee_id}")
async def update_profile(employee_id: UUID, payload: ProfileUpdate, user: User, session: SessionDep, key: IdempotencyKey):
    require_hr(user)
    digest, replay = await repo.replay(session, user, key, f"profile:{employee_id}", payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    await repo.profile(session, employee_id)
    await session.execute(text("INSERT INTO credential_profiles(employee_id) VALUES (:id) ON CONFLICT DO NOTHING"),
                          {"id": employee_id})
    row = await repo.one(session, "SELECT version FROM credential_profiles WHERE employee_id=:id FOR UPDATE", id=employee_id)
    if row["version"] != payload.expected_version:
        raise ConflictError("Thông tin nhân viên đã thay đổi")
    await session.execute(text("""UPDATE credential_profiles SET version=version+1,date_of_birth=:dob,
        identity_document_type=:identity_type,identity_document_number=:identity_number,
        identity_document_issued_on=:identity_issued_on,identity_document_issuer=:identity_issuer,
        provenance=:provenance,updated_by=:actor,updated_at=now() WHERE employee_id=:id"""),
        {"id": employee_id, "dob": payload.date_of_birth,
         "identity_type": payload.identity_document_type, "identity_number": payload.identity_document_number,
         "identity_issued_on": payload.identity_document_issued_on, "identity_issuer": payload.identity_document_issuer,
         "provenance": payload.provenance, "actor": user.user_id})
    await repo.audit(session, user, "credential.profile_changed", employee_id,
                     {"version": row["version"] + 1, "reason": payload.reason})
    return await repo.finish(session, user, key, digest, {"version": row["version"] + 1})


@router.get("/documents")
async def documents(user: User, session: SessionDep):
    return await repo.all_rows(session, """SELECT d.*,s.full_name,e.position FROM credential_documents d
        JOIN employees e ON e.id=d.employee_id JOIN staff s ON s.id=e.staff_id
        WHERE d.organization=:org AND (:reviewer OR d.employee_id=:employee)
        ORDER BY d.updated_at DESC LIMIT 100""", org=get_settings().operational_organization,
        reviewer=user.role in ("hr", "approver"), employee=user.employee_id)


@router.get("/checklist-evidence")
async def checklist_evidence(user: User, session: SessionDep):
    require_hr(user)
    return await repo.all_rows(session, """SELECT f.id::text AS file_id, f.filename,
        pi.id::text AS item_id, d.id::text AS document_id,
        e.id::text AS employee_id, s.full_name, pi.title AS item_title, pi.status,
        f.created_at
        FROM plan_evidence_files f
        JOIN plan_items pi ON pi.id=f.item_id
        JOIN onboarding_plans op ON op.id=pi.plan_id
        JOIN employees e ON e.id=op.employee_id
        JOIN staff s ON s.id=e.staff_id
        LEFT JOIN credential_documents d ON d.checklist_item_id=pi.id
        WHERE op.status='active' AND pi.status='waiting_approval'
          AND (pi.title ILIKE '%bằng%' OR pi.title ILIKE '%giấy phép%'
               OR pi.title ILIKE '%chứng chỉ%' OR pi.title ILIKE '%CCHN%')
        ORDER BY f.created_at DESC LIMIT 100""")


@router.post("/checklist-evidence/{item_id}/ocr")
async def ocr_checklist_evidence(item_id: UUID, background_tasks: BackgroundTasks, user: User, session: SessionDep):
    require_hr(user)
    result = await prepare_ocr(session, user, item_id)
    if result is None:
        raise InvalidInputError("Mục này chưa có ảnh giấy tờ phù hợp để quét OCR")
    document_id, version_id, run_id = result
    if version_id and run_id:
        background_tasks.add_task(process_document, document_id, version_id, run_id, user, allow_issuer_lookup=False)
    return {"id": str(document_id)}


@router.post("/documents", status_code=201)
async def create_document(payload: CreateDocument, user: User, session: SessionDep, key: IdempotencyKey):
    if user.role != "employee":
        raise ForbiddenError("Nhân viên đăng nhập để nộp giấy tờ của mình")
    if payload.is_simulation and get_settings().app_env == "production":
        raise ForbiddenError("Không tạo hồ sơ mô phỏng trong production")
    digest, replay = await repo.replay(session, user, key, "create", payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    doc_id = uuid4()
    plan = await repo.one(session, "SELECT id FROM onboarding_plans WHERE employee_id=:id AND status='active' FOR UPDATE",
                          id=user.employee_id)
    item_id = payload.checklist_item_id
    if item_id:
        if payload.is_simulation:
            raise ConflictError("Hồ sơ mô phỏng không gắn với công việc thật")
        item = await repo.one(session, """SELECT pi.id FROM plan_items pi
            JOIN onboarding_plans op ON op.id=pi.plan_id
            WHERE pi.id=:item AND op.employee_id=:employee AND op.status='active'
              AND pi.action_type IN ('upload','evidence') AND pi.verify_by='approver'
              AND pi.status NOT IN ('done','skipped') FOR UPDATE OF pi""",
            item=item_id, employee=user.employee_id)
        if not item:
            raise ConflictError("Công việc không phù hợp hoặc không thuộc lộ trình của bạn")
        if await repo.one(session, "SELECT id FROM credential_documents WHERE checklist_item_id=:item", item=item_id):
            raise ConflictError("Công việc đã có hồ sơ giấy tờ; hãy mở hồ sơ hiện tại để nộp lại")
        await session.execute(text("UPDATE plan_items SET status='waiting_approval' WHERE id=:id"), {"id": item_id})
    elif plan and not payload.is_simulation:
        item_id = uuid4()
        title = "Xác minh bằng Đại học Y Hà Nội" if payload.document_type == "HMU_UNIVERSITY_DIPLOMA" else "Xác minh giấy phép hành nghề"
        await session.execute(text("""INSERT INTO plan_items(id,plan_id,title,description,phase,origin,required,
            verify_by,action_type,status) VALUES (:id,:plan,:title,
            'Hệ thống tự đối chiếu nguồn cấp; trường hợp không khớp chuyển người phụ trách xác minh.','preboarding','hr',true,
            'approver','upload','waiting_approval')"""), {"id": item_id, "plan": plan["id"], "title": title})
    await session.execute(text("""INSERT INTO credential_documents
        (id,employee_id,organization,document_type,is_simulation,checklist_item_id,created_by)
        VALUES (:id,:employee,:org,:type,:simulation,:item,:actor)"""),
        {"id": doc_id, "employee": user.employee_id, "org": get_settings().operational_organization,
         "type": payload.document_type, "simulation": payload.is_simulation, "item": item_id, "actor": user.user_id})
    await repo.audit(session, user, "credential.created", doc_id, {"is_simulation": payload.is_simulation})
    return await repo.finish(session, user, key, digest, {"id": str(doc_id), "revision": 0})


@router.get("/documents/{document_id}")
async def detail(document_id: UUID, user: User, session: SessionDep):
    doc = await repo.document(session, document_id, user)
    records = await repo.all_rows(session, """SELECT cr.*, s.full_name AS actor_name, u.role AS actor_role
        FROM credential_records cr JOIN users u ON u.id=cr.created_by
        JOIN staff s ON s.id=u.staff_id WHERE cr.document_id=:id
        ORDER BY cr.created_at,cr.id""", id=document_id)
    profile = await repo.profile(session, doc["employee_id"])
    for record in records:
        kind = record["kind"].lower()
        pointer = "version_id" if kind == "version" else f"{kind}_id"
        record["is_current"] = str(record["id"]) == doc["state"].get(pointer)
        if kind == "comparison":
            record["is_current"] &= record["payload"].get("profile_hash") == fingerprint(profile)
    files = await repo.all_rows(session, """SELECT id,kind,content_type,sha256,metadata,created_at,retention_until,
        retention_until>now() AS available FROM credential_files WHERE document_id=:id ORDER BY created_at,id""", id=document_id)
    return {**doc, "records": records, "files": files, "employee_profile": profile}


@router.get("/documents/{document_id}/files/{file_id}")
async def download(document_id: UUID, file_id: UUID, user: User, session: SessionDep):
    await repo.document(session, document_id, user)
    row = await repo.one(session, """SELECT body,content_type FROM credential_files
        WHERE id=:id AND document_id=:doc AND retention_until>now()""", id=file_id, doc=document_id)
    if not row:
        from backend.exceptions import NotFoundError
        raise NotFoundError("Tệp không tồn tại hoặc đã hết thời hạn lưu")
    await repo.audit(session, user, "credential.file_viewed", document_id, {"file_id": str(file_id)})
    await session.commit()
    return Response(bytes(row["body"]), media_type=row["content_type"], headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": 'inline; filename="credential-image"', "Content-Security-Policy": "default-src 'none'"})


async def read_images(files):
    if not 1 <= len(files) <= 4:
        raise InvalidInputError("Nộp từ 1 đến 4 ảnh theo thứ tự trang/mặt")
    result = []
    for file in files:
        data = await file.read(MAX_BYTES + 1)
        metadata = await asyncio.to_thread(inspect_image, data)
        metadata.pop("normalized_png")
        result.append((data, metadata))
    return result


@router.post("/documents/{document_id}/versions")
async def upload_version(document_id: UUID, background_tasks: BackgroundTasks, user: User, session: SessionDep, key: IdempotencyKey,
                         expected_revision: int = Form(ge=0), files: list[UploadFile] = File(...)):
    require_employee(user)
    await repo.document(session, document_id, user)
    images = await read_images(files)
    request = {"expected_revision": expected_revision, "hashes": [hashlib.sha256(d).hexdigest() for d, _ in images]}
    doc, digest, replay = await begin_write(session, user, key, document_id, "upload", request)
    if replay is not None:
        return replay
    ids = [await repo.save_file(session, doc, user, data, meta, "IMAGE") for data, meta in images]
    version = await repo.add_record(session, doc, user, "VERSION", {"file_ids": ids, "previous_version_id": doc["state"].get("version_id")})
    state = {"version_id": version}
    if not doc["is_simulation"]:
        state["auto_status"] = "PROCESSING"
        state["auto_run_id"] = str(uuid4())
    result = await repo.update_state(session, doc, state, reopen=True)
    response = await repo.finish(session, user, key, digest, result)
    if not doc["is_simulation"]:
        background_tasks.add_task(process_document, document_id, version, state["auto_run_id"], user)
    return response


@router.post("/documents/{document_id}/auto-check")
async def retry_auto_check(document_id: UUID, payload: Versioned, background_tasks: BackgroundTasks,
                           user: User, session: SessionDep, key: IdempotencyKey):
    require_employee(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "auto-check", payload.model_dump())
    if replay is not None:
        return replay
    if (doc["is_simulation"] or doc["state"].get("auto_status") == "VERIFIED"
            or doc["state"].get("decision_id")):
        raise ConflictError("Hồ sơ này không cần tra cứu tự động")
    version_id = doc["state"].get("version_id")
    await repo.record(session, document_id, version_id, "VERSION")
    run_id = str(uuid4())
    result = await repo.update_state(session, doc, {"version_id": version_id, "auto_status": "PROCESSING",
                                                 "auto_run_id": run_id}, reopen=True)
    response = await repo.finish(session, user, key, digest, result)
    background_tasks.add_task(process_document, document_id, version_id, run_id, user)
    return response


@router.post("/documents/{document_id}/evidence")
async def upload_evidence(document_id: UUID, user: User, session: SessionDep, key: IdempotencyKey,
                          expected_revision: int = Form(ge=0), files: list[UploadFile] = File(...)):
    require_hr(user)
    await repo.document(session, document_id, user)
    images = await read_images(files)
    request = {"expected_revision": expected_revision, "hashes": [hashlib.sha256(d).hexdigest() for d, _ in images]}
    doc, digest, replay = await begin_write(session, user, key, document_id, "evidence", request)
    if replay is not None:
        return replay
    ids = [await repo.save_file(session, doc, user, data, meta, "EVIDENCE") for data, meta in images]
    result = await repo.update_state(session, doc, doc["state"])
    return await repo.finish(session, user, key, digest, {**result, "evidence_ids": ids})


@router.post("/documents/{document_id}/ocr")
async def run_ocr(document_id: UUID, payload: Versioned, user: User, session: SessionDep, key: IdempotencyKey):
    require_image_reviewer(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "ocr", payload.model_dump())
    if replay is not None:
        return replay
    version = await repo.record(session, document_id, doc["state"].get("version_id"), "VERSION")
    pages = []
    for file_id in version["payload"]["file_ids"]:
        row = await repo.one(session, "SELECT body FROM credential_files WHERE id=:id AND retention_until>now()", id=file_id)
        if not row:
            raise ConflictError("Ảnh đã hết thời hạn lưu; cần nộp lại")
        pages.append(bytes(row["body"]))
    settings = get_settings()
    output = await asyncio.to_thread(recognize, pages, settings.credential_ocr_python, settings.credential_ocr_timeout_seconds)
    output["version_id"] = str(version["id"])
    output["draft_fields"] = extract_fields(output["lines"])
    ocr_id = await repo.add_record(session, doc, user, "OCR", output)
    state = {"version_id": str(version["id"]), "ocr_id": ocr_id}
    result = await repo.update_state(session, doc, state, reopen=True)
    return await repo.finish(session, user, key, digest, result)


@router.post("/documents/{document_id}/extractions")
async def confirm(document_id: UUID, payload: ConfirmExtraction, user: User, session: SessionDep, key: IdempotencyKey):
    require_image_reviewer(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "confirm", payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    await repo.record(session, document_id, doc["state"].get("version_id"), "VERSION")
    number = payload.fields.diploma_number if doc["document_type"] == "HMU_UNIVERSITY_DIPLOMA" else payload.fields.license_number
    if not all((number, payload.fields.issuer, payload.fields.full_name)):
        raise InvalidInputError("Cần xác nhận số văn bằng/giấy phép, cơ quan cấp và họ tên từ ảnh")
    ocr_id = doc["state"].get("ocr_id")
    method = "MANUAL_TRANSCRIPTION"
    if ocr_id:
        ocr = await repo.record(session, document_id, ocr_id, "OCR")
        if ocr["payload"]["technical_status"] == "SUCCEEDED":
            method = "OCR_HUMAN_CONFIRMED"
    data = {**payload.model_dump(mode="json", exclude={"expected_revision"}), "method": method,
            "version_id": doc["state"]["version_id"], "ocr_id": ocr_id,
            "previous_extraction_id": doc["state"].get("extraction_id"),
            "source_recommendation": recommend_source(payload.fields.model_dump(mode="json"),
                                                       simulation=doc["is_simulation"])}
    extract_id = await repo.add_record(session, doc, user, "EXTRACTION", data)
    state = {k: v for k, v in doc["state"].items() if k in ("version_id", "ocr_id")}
    result = await repo.update_state(session, doc, {**state, "extraction_id": extract_id}, reopen=True)
    return await repo.finish(session, user, key, digest, result)


@router.post("/documents/{document_id}/llm-extraction")
async def llm_extraction(document_id: UUID, payload: Versioned, user: User, session: SessionDep, key: IdempotencyKey):
    require_employee(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "llm-extraction", payload.model_dump())
    if replay is not None:
        return replay
    previous = await repo.record(session, document_id, doc["state"].get("ocr_id"), "OCR")
    if previous["payload"]["technical_status"] != "SUCCEEDED":
        raise ConflictError("Cần OCR thành công trước khi trích trường bằng LLM")
    version = await repo.record(session, document_id, doc["state"]["version_id"], "VERSION")
    pages = []
    for index, file_id in enumerate(version["payload"]["file_ids"], 1):
        row = await repo.one(session, "SELECT metadata FROM credential_files WHERE id=:id AND retention_until>now()", id=file_id)
        if not row:
            raise ConflictError("Ảnh đã hết thời hạn lưu; cần nộp lại")
        pages.append({"page": index, "width": row["metadata"]["width"], "height": row["metadata"]["height"]})
    output = dict(previous["payload"])
    llm = await extract_with_llm(output["lines"], pages, get_settings())
    output["rule_draft_fields"] = extract_fields(output["lines"])
    output["llm"] = llm
    output["previous_ocr_id"] = str(previous["id"])
    output["draft_fields"] = llm.get("draft_fields", output["rule_draft_fields"])
    ocr_id = await repo.add_record(session, doc, user, "OCR", output)
    result = await repo.update_state(session, doc, {"version_id": doc["state"]["version_id"], "ocr_id": ocr_id}, reopen=True)
    return await repo.finish(session, user, key, digest, result)


@router.post("/documents/{document_id}/lookups")
async def lookup(document_id: UUID, payload: LookupRequest, user: User, session: SessionDep, key: IdempotencyKey):
    require_hr(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "lookup", payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    if not doc["is_simulation"]:
        allowed = ({"hmu-diploma-manual", "issuer-confirmation"}
                   if doc["document_type"] == "HMU_UNIVERSITY_DIPLOMA"
                   else {"hanoi-health-manual", "issuer-confirmation"})
        if payload.source_id not in allowed:
            raise ForbiddenError("Nguồn này nằm ngoài phạm vi hai loại giấy tờ Hà Nội")
    source = source_by_id(payload.source_id, simulation=doc["is_simulation"], production=get_settings().app_env == "production")
    extract = await repo.record(session, document_id, doc["state"].get("extraction_id"), "EXTRACTION")
    if extract["payload"].get("method") == "AUTO_OCR":
        raise ConflictError("Cần kiểm tra và lưu bản xác nhận thông tin OCR trước khi tra cứu")
    if source["mode"] == "MOCK":
        adapter = MockLookupAdapter()
    elif source["mode"] == "EXPERIMENTAL_PUBLIC_LOOKUP":
        adapter = PublicPortalCascadeAdapter()
    elif source["mode"] == "OFFICIAL_API":
        settings = get_settings()
        adapter = AuthorizedOfficialApiAdapter(settings.credential_official_api_url,
            settings.credential_official_api_allowed_host, settings.credential_official_api_token)
    else:
        adapter = ManualLookupAdapter()
    output = await asyncio.to_thread(adapter.lookup, extract["payload"]["fields"])
    data = {**output, "source": source, "mode": source["mode"], "is_simulation": doc["is_simulation"],
            "version_id": doc["state"]["version_id"], "extraction_id": str(extract["id"]),
            "query": {f: extract["payload"]["fields"].get(f) for f in ("license_number", "diploma_number", "issuer")},
            "observed_at": (datetime.now(UTC).isoformat()
                            if source["mode"] in {"MOCK", "OFFICIAL_API", "EXPERIMENTAL_PUBLIC_LOOKUP"}
                            else None)}
    lookup_id = await repo.add_record(session, doc, user, "LOOKUP", data)
    state = {k: v for k, v in doc["state"].items() if k not in ("comparison_id", "decision_id")}
    state["lookup_id"] = lookup_id
    if output["outcome"] != "PENDING_MANUAL":
        lookup_record = {"id": lookup_id, "payload": data}
        comparison_id, comparison_result = await add_comparison_record(session, doc, user, extract, lookup_record)
        state["comparison_id"] = comparison_id
        state["verification_route"] = comparison_result["routing"]
    result = await repo.update_state(session, doc, state, reopen=True)
    return await repo.finish(session, user, key, digest, result)


@router.post("/documents/{document_id}/manual-result")
async def manual_result(document_id: UUID, payload: ManualResult, user: User, session: SessionDep, key: IdempotencyKey):
    require_hr(user)
    validate_source_url(payload.source_url)
    if payload.observed_at > datetime.now(UTC) + timedelta(minutes=5):
        raise InvalidInputError("Thời điểm quan sát không thể ở tương lai")
    doc, digest, replay = await begin_write(session, user, key, document_id, "manual", payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    if str(payload.lookup_id) != doc["state"].get("lookup_id"):
        raise ConflictError("Lần tra cứu không còn áp dụng")
    previous = await repo.record(session, document_id, payload.lookup_id, "LOOKUP")
    if previous["payload"]["mode"] != "MANUAL_LOOKUP":
        raise ConflictError("Không thể ghi phản hồi thủ công vào nguồn máy/mô phỏng")
    evidence = []
    for file_id in payload.evidence_ids:
        file = await repo.one(session, """SELECT id,sha256 FROM credential_files WHERE id=:id
            AND document_id=:doc AND kind='EVIDENCE' AND retention_until>now()""", id=file_id, doc=document_id)
        if not file:
            raise InvalidInputError("Bằng chứng không thuộc hồ sơ hoặc đã hết thời hạn lưu")
        evidence.append({"id": str(file["id"]), "sha256": file["sha256"]})
    data = {**previous["payload"], **payload.model_dump(mode="json", exclude={"expected_revision"}),
            "previous_lookup_id": str(payload.lookup_id), "recorded_by": str(user.user_id), "evidence": evidence}
    lookup_id = await repo.add_record(session, doc, user, "LOOKUP", data)
    extract = await repo.record(session, document_id, doc["state"].get("extraction_id"), "EXTRACTION")
    lookup_record = {"id": lookup_id, "payload": data}
    comparison_id, comparison_result = await add_comparison_record(session, doc, user, extract, lookup_record)
    state = {k: v for k, v in doc["state"].items() if k not in ("comparison_id", "decision_id")}
    result = await repo.update_state(session, doc, {**state, "lookup_id": lookup_id,
        "comparison_id": comparison_id, "verification_route": comparison_result["routing"]}, reopen=True)
    return await repo.finish(session, user, key, digest, result)


@router.post("/documents/{document_id}/comparisons")
async def comparison(document_id: UUID, payload: Versioned, user: User, session: SessionDep, key: IdempotencyKey):
    require_hr(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "compare", payload.model_dump())
    if replay is not None:
        return replay
    extract = await repo.record(session, document_id, doc["state"].get("extraction_id"), "EXTRACTION")
    lookup = await repo.record(session, document_id, doc["state"].get("lookup_id"), "LOOKUP")
    if lookup["payload"]["outcome"] == "PENDING_MANUAL":
        raise ConflictError("HR cần ghi nhận kết quả tra cứu trước")
    comparison_id, result = await add_comparison_record(session, doc, user, extract, lookup)
    state = {k: v for k, v in doc["state"].items() if k != "decision_id"}
    response = await repo.update_state(session, doc, {**state, "comparison_id": comparison_id,
                                                       "verification_route": result["routing"]}, reopen=True)
    return await repo.finish(session, user, key, digest, response)


@router.post("/documents/{document_id}/decisions")
async def decision(document_id: UUID, payload: ProfessionalDecision, user: User, session: SessionDep, key: IdempotencyKey):
    require_approver(user)
    doc, digest, replay = await begin_write(session, user, key, document_id, "decision", payload.model_dump(mode="json"))
    if replay is not None:
        return replay
    if str(payload.comparison_id) != doc["state"].get("comparison_id"):
        raise ConflictError("Kết quả đối chiếu cũ không còn áp dụng")
    comparison = await repo.record(session, document_id, payload.comparison_id, "COMPARISON")
    result = comparison["payload"]
    if fingerprint(await repo.profile(session, doc["employee_id"])) != result["profile_hash"]:
        raise ConflictError("Hồ sơ nhân viên đã thay đổi; cần đối chiếu lại")
    if payload.decision == "ACCEPT_DOCUMENT":
        if doc["is_simulation"]:
            raise ForbiddenError("Hồ sơ mô phỏng không được chấp nhận hoặc hoàn thành checklist thật")
        if result["overall"] != "NO_CONFLICT_IN_AVAILABLE_FIELDS" or result["lookup_outcome"] != "FOUND":
            raise ConflictError("Cần giải quyết sai lệch/thiếu thông tin và đối chiếu lại trước khi chấp nhận")
        if result.get("identity_assessment") == "IDENTITY_CONFLICT":
            raise ConflictError("Thông tin định danh mâu thuẫn; cần giải quyết trước khi chấp nhận")
        if result.get("identity_assessment") != "SAME_PERSON_SUPPORTED" and doc["document_type"] != "HMU_UNIVERSITY_DIPLOMA":
            raise ConflictError("Chưa đủ dữ liệu chứng minh ba nguồn cùng chỉ tới một người; cần xác minh thêm")
        if result["license_status"] in ("SUSPENDED", "REVOKED", "EXPIRED"):
            raise ConflictError("Trạng thái nguồn cần chuyển xác minh; chưa được chấp nhận")
        today = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
        expiry = next(f for f in result["fields"] if f["field"] == "expires_on")
        if any(value and value < today for value in expiry["values"].values()):
            raise ConflictError("Có ngày hết hạn đã qua; cần bằng chứng gia hạn và đối chiếu lại")
        if not all((payload.identity_check, payload.scope_review, payload.validity_review)):
            raise InvalidInputError("Cần ghi căn cứ kiểm tra danh tính, phạm vi và hiệu lực")
        # No acceptance once the evidence/images have expired under the configured policy.
        lookup = await repo.record(session, document_id, doc["state"]["lookup_id"], "LOOKUP")
        version = await repo.record(session, document_id, doc["state"]["version_id"], "VERSION")
        required_files = version["payload"]["file_ids"] + lookup["payload"].get("evidence_ids", [])
        for file_id in required_files:
            if not await repo.one(session, "SELECT id FROM credential_files WHERE id=:id AND retention_until>now()", id=file_id):
                raise ConflictError("Bằng chứng đã hết thời hạn lưu; cần xác minh lại")
    data = payload.model_dump(mode="json", exclude={"expected_revision"})
    data["is_simulation"] = doc["is_simulation"]
    decision_id = await repo.add_record(session, doc, user, "DECISION", data)
    response = await repo.update_state(session, doc, {**doc["state"], "decision_id": decision_id})
    if doc["checklist_item_id"]:
        status = {"ACCEPT_DOCUMENT": "done", "REQUEST_MORE_INFO": "in_progress", "ESCALATE": "blocked",
                  "REJECT_DOCUMENT": "blocked"}[payload.decision]
        await session.execute(text("""UPDATE plan_items SET status=:status,
            completed_at=CASE WHEN :status='done' THEN now() ELSE NULL END,
            completed_by=CASE WHEN :status='done' THEN CAST(:actor AS uuid) ELSE NULL END,
            evidence=CAST(:evidence AS jsonb) WHERE id=:id"""),
            {"id": doc["checklist_item_id"], "status": status, "actor": user.user_id,
             "evidence": repo.json_value({"credential_document_id": str(document_id), "decision_id": decision_id})})
    return await repo.finish(session, user, key, digest, response)
