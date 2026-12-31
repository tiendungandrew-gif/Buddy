"""Shared domain vocabulary — the single Python spelling of each value set.

These mirror the CHECK constraints in `db/schema.sql`, which stays the source of
truth; `tests/test_domain_vocabulary.py` fails if the two drift apart.

Before this module the same value set was written up to four ways: a frozenset in
a controller, a regex in a route, a `Literal[...]` in a Pydantic model and bare
strings in SQL. Adding one status meant finding all four.
"""

from enum import StrEnum


class Vocabulary(StrEnum):
    """StrEnum plus the three shapes the codebase actually needs from a value set.

    `values()` is used instead of `"x" in SomeEnum` on purpose: that shorthand
    only works on Python 3.12+, and this project builds and tests on 3.11.
    """

    @classmethod
    def values(cls) -> frozenset[str]:
        return frozenset(member.value for member in cls)

    @classmethod
    def pattern(cls) -> str:
        """Regex for a FastAPI `Query(pattern=...)` constraint."""
        return "^(" + "|".join(member.value for member in cls) + ")$"

    @classmethod
    def allows(cls, value: str | None) -> bool:
        return value in cls.values()


class Role(Vocabulary):
    """Roles authenticated by the API.

    `approver` is the credential professional reviewer. It must be assigned to
    the facility's professional/technical responsible person or a documented
    delegate. It is not an HR permission.
    """

    EMPLOYEE = "employee"
    HR = "hr"
    APPROVER = "approver"


class EmployeeStatus(Vocabulary):
    PREBOARDING = "preboarding"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    TERMINATED = "terminated"


class OnboardingPhase(Vocabulary):
    PREBOARDING = "preboarding"
    DAY1 = "day1"
    WEEK1 = "week1"
    DAY30 = "day30"
    DAY60 = "day60"
    DAY90 = "day90"


class PlanItemStatus(Vocabulary):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    WAITING_APPROVAL = "waiting_approval"
    DONE = "done"
    SKIPPED = "skipped"
    BLOCKED = "blocked"

    @classmethod
    def closed(cls) -> tuple[str, ...]:
        """Items no longer counted as outstanding work."""
        return (cls.DONE.value, cls.SKIPPED.value)


class VerifyBy(Vocabulary):
    SELF = "self"
    SYSTEM = "system"
    APPROVER = "approver"


class ActionType(Vocabulary):
    """Thao tác người mới phải làm để đóng mục — FE map trực tiếp sang widget.

    Server suy ra một lần trong `services/plan_draft.action_type_for`; FE không suy lại.
    """

    CHECK = "check"        # tự tích, không nộp gì
    FORM = "form"          # điền phiếu
    UPLOAD = "upload"      # kéo thả ảnh/PDF (bản gốc chứng chỉ)
    EVIDENCE = "evidence"  # nộp minh chứng rồi chờ người hướng dẫn xác nhận
    SYSTEM = "system"      # hệ thống tự ghi nhận kết quả


class ApprovalStatus(Vocabulary):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class ContractType(Vocabulary):
    FULLTIME = "fulltime"
    PROBATION = "probation"
    INTERN = "intern"
    PARTTIME = "parttime"
    COLLABORATOR = "collaborator"


class Shift(Vocabulary):
    OFFICE = "office"
    ROTATING = "rotating"
    NIGHT = "night"


class Volatility(Vocabulary):
    LOW = "low"
    HIGH = "high"


class TopicState(Vocabulary):
    OK = "ok"
    STALE = "stale"


class PlanItemOrigin(Vocabulary):
    """Where a plan item came from. Only `requirement` items may be mandatory from the start;
    an agent item is always optional (DB CHECK `agent_item_optional`)."""

    REQUIREMENT = "requirement"
    AGENT = "agent"
    HR = "hr"


class CoverageMode(Vocabulary):
    """How a plan item satisfies a mandatory requirement."""

    STANDARD = "standard"
    PRIOR_CERT = "prior_cert"


class IntakeBatchStatus(Vocabulary):
    PROCESSING = "processing"
    READY = "ready"
    COMMITTED = "committed"
    CANCELLED = "cancelled"


class IntakeItemStatus(Vocabulary):
    UPLOADED = "uploaded"
    EXTRACTING = "extracting"
    NEEDS_REVIEW = "needs_review"
    CREATED = "created"
    REJECTED = "rejected"


class MatchMethod(Vocabulary):
    FILE_CV = "file_cv"
    EMAIL = "email"
    PHONE = "phone"


class IntakeFlag(Vocabulary):
    CV_OCR_USED = "cv_ocr_used"
    CV_OCR_LOW_CONFIDENCE = "cv_ocr_low_confidence"
    CV_OCR_REVIEWED = "cv_ocr_reviewed"
    CV_BLANK_PAGE = "cv_blank_page"
    CV_READ_TIMEOUT = "cv_read_timeout"
    CV_READ_FAILED = "cv_read_failed"
    CV_PAGE_LIMIT = "cv_page_limit"
    CV_IMAGE_LIMIT = "cv_image_limit"
    CV_OCR_DISABLED = "cv_ocr_disabled"
    CV_OCR_UNAVAILABLE = "cv_ocr_unavailable"
    CV_OCR_FAILED = "cv_ocr_failed"
    CV_OCR_UNREADABLE = "cv_ocr_unreadable"
    CV_DOCX_CONVERTER_UNAVAILABLE = "cv_docx_converter_unavailable"
    MISSING_DECISION = "missing_decision"
    DUPLICATE = "duplicate"
    POSSIBLE_REHIRE = "possible_rehire"
    INSTRUCTION_LIKE_CONTENT = "instruction_like_content"
    ROSTER_CV_MISMATCH = "roster_cv_mismatch"
    UNKNOWN_MANAGER = "unknown_manager"
    FALLBACK_REQUIREMENT_SET = "fallback_requirement_set"
    NO_CV = "no_cv"
    HAS_PHOTO = "has_photo"
    NO_PHOTO = "no_photo"
    UNREADABLE = "unreadable"
    NOT_PERSONALIZED = "not_personalized"
    ITEM_REJECTED = "item_rejected"
    REQUIREMENT_BACKFILLED = "requirement_backfilled"

    @classmethod
    def blocking(cls) -> frozenset[str]:
        """Flags that stop a row from being created until HR resolves them (PRD FR-2.12).
        `instruction_like_content` stops creation only until HR acknowledges it."""
        return frozenset({cls.MISSING_DECISION, cls.DUPLICATE, cls.POSSIBLE_REHIRE,
                          cls.INSTRUCTION_LIKE_CONTENT, cls.CV_OCR_LOW_CONFIDENCE})

    @classmethod
    def blocks(cls, flags: "set[str] | list[str]", *, instruction_acknowledged: bool) -> bool:
        """True while any flag still stops the row from being created."""
        remaining = set(flags) & cls.blocking()
        if instruction_acknowledged:
            remaining.discard(cls.INSTRUCTION_LIKE_CONTENT)
        return bool(remaining)


class RejectReason(Vocabulary):
    """Stable codes for agent plan items dropped by the coverage check (PRD §7.5)."""

    UNKNOWN_REQUIREMENT = "unknown_requirement"
    DUPLICATE_COVERAGE = "duplicate_coverage"
    DUE_AFTER_REQUIREMENT = "due_after_requirement"
    CERT_NOT_ACCEPTED = "cert_not_accepted"
    QUOTE_MISSING = "quote_missing"
    QUOTE_NOT_FOUND = "quote_not_found"
    DUPLICATE_TITLE = "duplicate_title"
    OVER_LIMIT = "over_limit"
    EVIDENCE_NOT_FOUND = "evidence_not_found"
