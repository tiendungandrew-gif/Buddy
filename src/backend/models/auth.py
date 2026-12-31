from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.domain import Role
from backend.models.fields import Email
from backend.services.plans.guidance import group_of, surface_of


class LoginRequest(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    authenticated: Literal[True] = True
    expires_in: int
    # Cookie là HttpOnly nên trình duyệt không đọc được role trong token; trả ở body để FE
    # biết mở /me hay /hr. Không phải thứ để phân quyền — mọi endpoint vẫn đọc role từ token.
    role: str
    first_login: bool
    must_change_password: bool = False


class Identity(BaseModel):
    """Người đang đăng nhập, đủ cho thanh tiêu đề: tên, chức danh, khu vực được vào."""

    user_id: UUID
    email: str
    role: str
    full_name: str
    title: str | None = None
    department: str | None = None
    employee_id: UUID | None = None
    must_change_password: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordResponse(BaseModel):
    ok: bool = True
    message: str = "Đổi mật khẩu thành công"


class ChecklistItem(BaseModel):
    id: UUID
    title: str
    description: str | None = None
    phase: str
    status: str
    due_at: str | None = None
    verify_by: str
    # Widget FE dùng để đóng mục: check | form | upload | evidence | system.
    action_type: str = "check"
    origin: str = "hr"
    required: bool = True
    overdue: bool = False
    # Người xác nhận mục này; None = chưa gán người phụ trách.
    owner_name: str | None = None
    owner_title: str | None = None
    # {reason, cv_quote?, mode?} — vì sao mục này có trong lộ trình của riêng người này.
    rationale: dict[str, Any] | None = None
    # {note, files: [{name, size}], submitted_at} — minh chứng nhân viên đã nộp.
    evidence: dict[str, Any] | None = None
    credential_review: bool = False
    # Khu thực hiện hiện ra dưới phần hướng dẫn, do server quyết định một lần
    # (`services.plan_guidance.surface_of`). FE không suy lại: chữ trong hướng dẫn và widget ở
    # dưới phải cùng một quyết định, nếu không người mới đọc một đằng làm một nẻo.
    surface: str = "note"
    # Nhóm việc (`plan_guidance.GROUP_LABELS`): vì sao mục này nhận cách minh chứng đó.
    group: str = "khac"

    @model_validator(mode="after")
    def decide_surface(self):
        data = self.model_dump()
        self.group, self.surface = group_of(data), surface_of(data)
        return self

    @field_validator("evidence")
    @classmethod
    def hide_quiz_answer_key(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return {key: part for key, part in value.items() if key != "learning_quiz_private"} if value else value


class Contact(BaseModel):
    id: UUID
    kind: Literal["manager", "mentor", "topic_owner"]
    full_name: str
    title: str | None = None
    department: str | None = None
    email: str | None = None
    phone: str | None = None


class AccessRequest(BaseModel):
    plan_item_id: UUID | None = None
    """Phiếu chờ người duyệt, nhìn từ phía nhân viên: xem được trạng thái, không quyết định."""

    id: UUID
    kind: str
    payload: dict[str, Any]
    status: str
    reason: str | None = None
    requested_at: str
    sla_due_at: str
    decided_at: str | None = None
    approver_name: str | None = None


class EvidenceFile(BaseModel):
    id: UUID | None = None
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0, le=10 * 1024 * 1024)


class EvidenceSubmission(BaseModel):
    """Metadata của minh chứng đã tải lên, hoặc ghi chú không có tệp."""

    note: str = Field(default="", max_length=2000)
    files: list[EvidenceFile] = Field(default_factory=list, max_length=5)


class MemoryNote(BaseModel):
    id: UUID
    kind: str
    content: str
    created_at: str


class SecurityEvent(BaseModel):
    id: int
    actor_user_id: UUID | None
    employee_id: UUID | None
    document_id: str | None
    chunk_id: int | None
    reason: str | None
    at: str


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: UUID
    role: Role
    employee_id: UUID | None
    email: str
    must_change_password: bool = False
