from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.domain import ContractType, OnboardingPhase, PlanItemStatus, Shift, VerifyBy
from backend.models.auth import ChecklistItem
from backend.models.fields import Email, OrgLabel, PersonName

# Một quyết định đóng mục của người khác phải nêu được căn cứ; độ dài tối thiểu để một chữ
# "ok" không tính là giải trình.
MIN_DECISION_REASON = 10


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class EmployeeCreate(BaseModel):
    # Enums validate the input but are stored as plain strings: these values are
    # bound straight into SQL, and the DB column is text with a CHECK constraint.
    model_config = ConfigDict(use_enum_values=True, validate_default=True)

    full_name: PersonName
    email: Email
    position: OrgLabel
    department: OrgLabel
    branch: OrgLabel
    contract_type: ContractType
    start_date: date
    manager_staff_id: UUID | None = None
    shift: Shift = Shift.OFFICE


class EmployeeProfile(BaseModel):
    id: UUID
    full_name: str
    email: str | None = None
    position: str
    department: str
    branch: str
    contract_type: str
    start_date: date
    shift: str
    status: str
    consent_at: datetime | None = None
    has_photo: bool = False
    manager_name: str | None = None
    mentor_name: str | None = None


class TodayItem(ChecklistItem):
    """Việc đến hạn hôm nay. Cùng hình dạng một mục checklist để FE không phải map hai lần."""


class ReadingAcknowledgment(BaseModel):
    document_id: UUID
    version: str = Field(min_length=1, max_length=100)
    progress: Literal[100]
    acknowledged: Literal[True]


class LearningQuizSubmit(BaseModel):
    quiz_id: UUID
    answers: list[int] = Field(min_length=3, max_length=3)


class LearningQuizStartResponse(BaseModel):
    status: Literal["quiz", "manual_review"]
    quiz: dict[str, Any] | None = None
    feedback: str | None = None
    item: ChecklistItem | None = None


class LearningQuizResultResponse(BaseModel):
    # manual_review: hết lượt tự ôn, công việc chuyển người phụ trách — không phải một dạng "đạt".
    status: Literal["passed", "retry", "manual_review"]
    score: int
    total: int
    attempts: int = 0
    max_attempts: int = 0
    review: list[dict[str, Any]]
    item: ChecklistItem


class EmployeeSummary(BaseModel):
    id: UUID
    full_name: str
    position: str
    department: str
    start_date: date
    status: str
    has_photo: bool = False
    completion_percent: float
    overdue_count: int


class EmployeeDetail(EmployeeProfile):
    login_email: str | None = None
    account_active: bool | None = None
    last_login_at: datetime | None = None
    # `ChecklistItem`, không phải dict thô: `group` và `surface` do server suy ra trong validator
    # của nó, nên HR đọc dict thô là nhìn một mục thiếu đúng hai trường quyết định cách làm việc —
    # FE đã khai `ChecklistRow = PlanItem` và gọi `item.surface`, nên nó âm thầm luôn rỗng.
    checklist: list[ChecklistItem] = Field(default_factory=list)
    # Tiến độ học tập và mức hội nhập (`services/learning_progress`), suy từ chính `checklist`.
    learning: dict[str, Any] = Field(default_factory=dict)
    plan_id: UUID | None = None
    revision: int | None = None


class HRPlanItemPatch(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    due_at: datetime | None = None
    owner_staff_id: UUID | None = None
    status: PlanItemStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=500)
    # Mô tả là chỗ HR viết thêm cho trường hợp lộ trình chuẩn không nói tới (ONB-02).
    # Cùng giới hạn với `DraftItem.description` để sửa trước và sau khi tạo người giống nhau.
    description: str | None = Field(default=None, max_length=5000)
    reason: str | None = Field(default=None, min_length=3, max_length=2000)

    @model_validator(mode="after")
    def closing_an_item_needs_a_reason(self):
        """Chốt hộ một mục (done/skipped) phải nêu đã kiểm cái gì — đây là đường vòng qua mọi
        cơ chế xác minh của nhân viên, nên nó phải để lại căn cứ."""
        if self.status in PlanItemStatus.closed() and len((self.reason or "").strip()) < MIN_DECISION_REASON:
            raise ValueError(f"reason phải có ít nhất {MIN_DECISION_REASON} ký tự khi chốt hoặc bỏ qua một mục")
        return self


class HRPlanItemCreate(BaseModel):
    """Công việc HR tự thêm vào một lộ trình đang chạy (ONB-03).

    Không nhận `action_type`: server suy ra một lần trong `plan_draft.action_type_for`, như mọi
    mục khác. Không nhận `origin`: mục HR thêm luôn là `hr` — DB CHECK chặn mục `agent` bắt buộc
    và `requirement` không mang khoá yêu cầu.
    """

    model_config = ConfigDict(use_enum_values=True, extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    phase: OnboardingPhase
    due_at: datetime | None = None
    owner_staff_id: UUID | None = None
    verify_by: VerifyBy = VerifyBy.SELF
    required: bool = False
    topic_key: str | None = Field(default=None, max_length=100)
    reason: str = Field(min_length=MIN_DECISION_REASON, max_length=2000)


class AccessRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    system: str = Field(min_length=1, max_length=100)
    permissions: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=3, max_length=2000)


class SupportQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=3, max_length=2000)


class OnboardingCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=3, max_length=2000)


class AccountDeactivation(BaseModel):
    """Vô hiệu hoá tài khoản là việc HR phải giải trình, nên lý do bắt buộc và vào `audit_log`."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=3, max_length=2000)


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_a_reason_either_way(self):
        """Đồng ý cũng phải nêu căn cứ, không chỉ từ chối.

        Một nút "đạt" không cần giải trình là đóng dấu cho qua: người duyệt không phải nhớ mình
        đã kiểm cái gì, và người được duyệt không biết mình đạt vì sao.
        """
        if len((self.reason or "").strip()) < MIN_DECISION_REASON:
            raise ValueError(f"reason phải có ít nhất {MIN_DECISION_REASON} ký tự nêu căn cứ của quyết định")
        return self


class EscalationAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=10000)
    added_to_kb: bool = False


class ChangesetCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class NoticeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=10000)
    priority: Literal["normal", "attention", "urgent"] = "normal"
    topic_key: str | None = Field(default=None, max_length=100)
    authority: str = Field(min_length=1, max_length=200)
    effective_from: datetime
    expires_at: datetime
    scope: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("effective_from", "expires_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must include a timezone")
        return value


class CursorPage(BaseModel):
    items: list[dict[str, Any]]
    next_cursor: int | None = None

class RequirementScope(BaseModel):
    """Phạm vi của một bộ yêu cầu. Để trống một khoá = áp dụng cho mọi giá trị của khoá đó."""

    name: str = Field(min_length=1, max_length=200)
    position: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=200)
    contract_type: str | None = Field(default=None, max_length=50)


class RequirementApproval(RequirementScope):
    """Bản HR đã đọc và giữ lại. `items` là dữ liệu chưa đáng tin: server kiểm lại từ đầu."""

    as_of: date
    items: list[dict[str, Any]] = Field(min_length=1, max_length=50)
