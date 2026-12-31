"""Contracts for CV intake: what the LLM may return, and what HR sees.

`ProposedItem` deliberately has no `verify_by` and no `required`: the agent has no way to
say "this item is mandatory". Those two fields are set by code from the requirement set
(PRD §7.5), and a DB CHECK backs that up.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.domain import ActionType, CoverageMode, OnboardingPhase, PlanItemOrigin, VerifyBy

OwnerRole = Literal["hr", "it", "mentor", "manager"]

# Excel column (as stored in intake_items.roster) → EmployeeCreate field.
ROSTER_TO_EMPLOYEE = {
    "ho_ten": "full_name",
    "email_ca_nhan": "email",
    "vi_tri": "position",
    "phong_ban": "department",
    "chi_nhanh": "branch",
    "loai_hd": "contract_type",
    "ngay_bat_dau": "start_date",
    "ca_lam": "shift",
}


def employee_fields(roster: dict[str, Any]) -> dict[str, Any]:
    """Roster values as EmployeeCreate input. Missing text cells become "" so validation
    reports them against their column instead of as a type error."""
    fields = {name: roster.get(column) for column, name in ROSTER_TO_EMPLOYEE.items()}
    for name in ("full_name", "email", "position", "department", "branch"):
        fields[name] = fields[name] or ""
    fields["shift"] = fields["shift"] or "office"
    return fields


class Quoted(BaseModel):
    cv_quote: str = Field(description="Câu trích NGUYÊN VĂN từ CV làm căn cứ cho mục này")


class Experience(Quoted):
    role: str
    field: str = Field(description="Lĩnh vực / khoa / phòng ban")
    years: float | None = None


class Skill(Quoted):
    name: str


class SystemUsed(Quoted):
    name: str = Field(description="Hệ thống / phần mềm đã dùng, VD HIS, EMR, CRM")


class Certificate(Quoted):
    name: str
    issuer: str | None = None
    year: int | None = None


class Interest(Quoted):
    """Sở thích / hoạt động ngoài chuyên môn, chỉ dùng để gợi mục hoà nhập — không phải năng lực.

    Thuộc tính đời sống riêng (tôn giáo, chính trị, dân tộc, sức khoẻ, hôn nhân) bị loại ở
    `personalize.extract_profile`: lộ trình do HR và quản lý khoa đọc, nên không được dựng trên đó.
    """

    name: str


class CapabilityProfile(BaseModel):
    """What the CV says this person already knows. Every entry carries its evidence."""

    experience: list[Experience] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    systems: list[SystemUsed] = Field(default_factory=list)
    certificates: list[Certificate] = Field(default_factory=list)
    interests: list[Interest] = Field(default_factory=list)


class ProposedItem(BaseModel):
    title: str = Field(description="Bị thay bằng tiêu đề chuẩn nếu fulfills khác null")
    description: str = Field(max_length=3500, description="3–5 bước thực hiện cụ thể, xuống dòng; dựa hồ sơ và nguồn được cung cấp")
    phase: OnboardingPhase
    offset_days: int = Field(description="Hạn, tính theo số ngày so với ngày bắt đầu")
    owner_role: OwnerRole | None = None
    fulfills: str | None = Field(default=None, description="key của yêu cầu bắt buộc mà mục này đáp ứng")
    mode: CoverageMode = Field(
        default=CoverageMode.STANDARD,
        description="prior_cert: nộp bản gốc chứng chỉ thay cho đào tạo; chỉ khi yêu cầu cho phép",
    )
    reason: str = Field(description="Một câu giải thích vì sao người này cần mục này")
    cv_quote: str | None = Field(default=None, description="Nguyên văn trong CV; bắt buộc khi mode=prior_cert")
    source_chunk_id: str | None = Field(
        default=None, description="chunk_id của đoạn bằng_chứng mà mục này dựa vào; chỉ chọn trong danh sách đã cho"
    )


class ProposedPlan(BaseModel):
    items: list[ProposedItem]


# ---- HTTP contracts ----


class IntakeBatchCreated(BaseModel):
    batch_id: UUID


class DraftItem(BaseModel):
    """One plan item as HR edits it on the review screen (same shape as intake_items.draft_items)."""

    source_key: str | None = None
    origin: PlanItemOrigin = PlanItemOrigin.HR
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    phase: OnboardingPhase
    offset_days: int | None = Field(default=None, ge=-60, le=365)
    deadline_event: str | None = None
    owner_role: OwnerRole | None = None
    verify_by: VerifyBy = VerifyBy.SELF
    # Widget FE dùng để đóng mục; server suy ra, HR không sửa tay.
    action_type: ActionType = ActionType.CHECK
    required: bool = False
    weight: int = Field(default=1, ge=1, le=10)
    topic_key: str | None = None
    sort_order: int = 1000
    rationale: dict[str, Any] | None = None


class CoverageEntry(BaseModel):
    key: str
    title: str
    covered_by: int | None  # index into draft_items
    how: Literal["standard", "prior_cert", "backfilled"] | None


class IntakeItemOut(BaseModel):
    id: UUID
    row_number: int | None
    roster: dict[str, Any] | None
    row_errors: dict[str, str]
    cv_filename: str | None
    has_photo: bool = False
    photo_source: str | None = None
    match_method: str | None
    flags: list[str]
    instruction_acknowledged: bool
    blocked: bool
    status: str
    created_employee_id: UUID | None
    requirement_set: str | None
    draft_items: list[dict[str, Any]] | None
    rejected_items: list[dict[str, Any]]
    coverage: list[CoverageEntry]


class IntakeBatchOut(BaseModel):
    id: UUID
    roster_file: str
    status: str
    created_at: datetime
    purge_after: datetime
    items: list[IntakeItemOut]


class IntakeItemPatch(BaseModel):
    """One HR action on one row. Only the field matching `action` is read."""

    action: Literal["roster", "draft_items", "regenerate", "requirements_only", "acknowledge_instruction", "acknowledge_cv", "reject"]
    roster: dict[str, Any] | None = None
    draft_items: list[DraftItem] | None = None


class CommitRowResult(BaseModel):
    item_id: UUID
    status: Literal["created", "already_created", "blocked", "error"]
    employee_id: UUID | None = None
    login_email: str | None = None  # the account the new hire logs in with
    initial_password: str | None = None  # only in the response that created the login
    error: str | None = None
    email_status: Literal["sent", "already_sent", "not_configured", "failed"] | None = None
    email_error: str | None = None
