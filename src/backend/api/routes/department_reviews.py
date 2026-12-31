"""Employee submission and department reviewer decisions for practice discussions."""

import asyncio
import json
import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi import Response as FastAPIResponse
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.api.dependencies import SessionDep
from backend.api.policies import CurrentUser, EmployeeUser, HRUser, require_role
from backend.auth import hash_password
from backend.exceptions import ConflictError, ForbiddenError, InvalidInputError
from backend.models.auth import AuthenticatedUser, ChecklistItem
from backend.models.fields import Email
from backend.repositories import department_reviews

router = APIRouter(tags=["department-reviews"])
ApproverUser = Annotated[AuthenticatedUser, Depends(require_role("approver"))]


class ReviewSubmission(BaseModel):
    note: str = Field(default="", max_length=1000)


class ReviewerAccount(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: Email
    department: str = Field(min_length=2, max_length=200)


@router.get("/hr/department-reviewers")
async def list_reviewer_accounts(user: HRUser, session: SessionDep):
    rows = (await session.execute(text("""
        SELECT u.id, u.email, s.full_name, s.department, (u.is_active AND s.is_active) AS is_active
        FROM users u JOIN staff s ON s.id=u.staff_id
        WHERE u.role='approver' ORDER BY s.department, s.full_name
    """))).mappings().all()
    return [dict(row) for row in rows]


@router.post("/hr/department-reviewers", status_code=201)
async def create_reviewer_account(payload: ReviewerAccount, response: FastAPIResponse, user: HRUser, session: SessionDep):
    name = payload.full_name.strip()
    department = payload.department.strip()
    if len(name) < 2 or len(department) < 2:
        raise InvalidInputError("Cần tên và khoa/phòng hợp lệ")
    # Khoa có nhân viên, HOẶC có bộ yêu cầu đang dùng: tên trong bộ yêu cầu chính là chuỗi khớp cột
    # Phòng ban lúc nhập nhân sự, nên HR cấp người phụ trách được trước khi khoa có người mới đầu tiên.
    department_exists = (await session.execute(text("""
        SELECT 1 FROM employees WHERE department=:department
        UNION ALL SELECT 1 FROM requirement_sets WHERE department=:department AND is_active
        LIMIT 1
    """), {"department": department})).scalar_one_or_none()
    if not department_exists:
        raise InvalidInputError("Khoa/phòng chưa có nhân viên hoặc bộ yêu cầu nào; nhập bộ yêu cầu của khoa trước")
    login_exists = (await session.execute(text("SELECT 1 FROM users WHERE email=:email"),
                                          {"email": payload.email})).scalar_one_or_none()
    if login_exists:
        raise ConflictError("Email đã có tài khoản đăng nhập")
    existing = (await session.execute(text("""
        SELECT s.id, s.department, s.is_active, u.id AS user_id
        FROM staff s LEFT JOIN users u ON u.staff_id=s.id WHERE s.email=:email
        FOR UPDATE OF s
    """), {"email": payload.email})).mappings().one_or_none()
    if existing and (existing["user_id"] or not existing["is_active"] or existing["department"] != department):
        raise ConflictError("Email đã có tài khoản hoặc hồ sơ nhân sự thuộc khoa khác")
    if existing:
        staff_id = existing["id"]
    else:
        staff_id = (await session.execute(text("""
            INSERT INTO staff(full_name,title,department,email) VALUES (:name,'Người phụ trách khoa',:department,:email)
            RETURNING id
        """), {"name": name, "department": department, "email": payload.email})).scalar_one()
    password = secrets.token_urlsafe(18)
    password_hash = await asyncio.to_thread(hash_password, password)
    account_id = (await session.execute(text("""
        INSERT INTO users(staff_id,email,password_hash,role)
        VALUES (:staff_id,:email,:password_hash,'approver') RETURNING id
    """), {"staff_id": staff_id, "email": payload.email, "password_hash": password_hash})).scalar_one()
    await session.execute(text("""
        INSERT INTO audit_log(actor_user_id,action,target_type,target_id,payload)
        VALUES (:actor,'department_reviewer_created','user',:target,CAST(:payload AS jsonb))
    """), {"actor": user.user_id, "target": str(account_id),
           "payload": json.dumps({"department": department}, ensure_ascii=False)})
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"id": account_id, "email": payload.email, "department": department, "initial_password": password}


@router.post("/me/checklist/{item_id}/department-review", response_model=ChecklistItem)
async def submit_review(item_id: UUID, payload: ReviewSubmission, user: EmployeeUser, session: SessionDep):
    return ChecklistItem.model_validate(dict(await department_reviews.submit(session, user.employee_id, item_id, payload.note)))


@router.get("/approver/department-reviews")
async def pending_reviews(user: ApproverUser, session: SessionDep):
    return await department_reviews.list_pending(session, user.user_id)


async def read_audio(file: UploadFile | None) -> tuple[str, bytes] | None:
    if file is None:
        return None
    content_type = (file.content_type or "").split(";", 1)[0].lower()
    body = await file.read(10 * 1024 * 1024 + 1)
    valid = ((content_type == "audio/webm" and body.startswith(b"\x1a\x45\xdf\xa3"))
             or (content_type == "audio/ogg" and body.startswith(b"OggS"))
             or (content_type == "audio/mp4" and len(body) > 8 and body[4:8] == b"ftyp"))
    if not valid or len(body) > 10 * 1024 * 1024:
        raise InvalidInputError("Ghi âm phải là WebM, Ogg hoặc MP4 hợp lệ, tối đa 10 MB")
    return content_type, body


@router.post("/approver/department-reviews/{item_id}/decision")
async def decide_review(
    item_id: UUID, user: ApproverUser, session: SessionDep,
    decision: str = Form(...), feedback_text: str = Form(default=""), audio: UploadFile | None = File(default=None),
):
    if len(feedback_text) > 3000:
        raise InvalidInputError("Nhận xét tối đa 3000 ký tự")
    return await department_reviews.decide(
        session, user.user_id, item_id, decision, feedback_text, await read_audio(audio),
    )


@router.get("/department-reviews/{item_id}/audio")
async def review_audio(item_id: UUID, user: CurrentUser, session: SessionDep):
    if user.role not in ("employee", "approver"):
        raise ForbiddenError("Không có quyền nghe phản hồi")
    row = await department_reviews.audio_for(session, user.user_id, user.employee_id, item_id)
    return Response(content=bytes(row["body"]), media_type=row["content_type"],
                    headers={"Cache-Control": "no-store", "Content-Disposition": "inline"})
