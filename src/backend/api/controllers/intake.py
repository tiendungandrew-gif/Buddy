"""HR intake use cases: drop Excel + CVs, plan each person in the background, review, create.

No FastAPI here (SAD §5.1): the route reads upload bytes and schedules `process_batch`.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth import generate_initial_password, hash_password
from backend.config import get_settings
from backend.db import Session
from backend.domain import CoverageMode, IntakeFlag, IntakeItemStatus, PlanItemOrigin
from backend.exceptions import ConflictError, DomainError, InvalidInputError
from backend.models.auth import AuthenticatedUser
from backend.models.intake import (
    CommitRowResult,
    CoverageEntry,
    DraftItem,
    IntakeBatchOut,
    IntakeItemOut,
    IntakeItemPatch,
    ProposedPlan,
)
from backend.repositories import employees as employees_repo
from backend.repositories import intake as intake_repo
from backend.services.intake.files import (
    OPTIONAL_COLUMNS,
    REQUIRED_COLUMNS,
    cv_suffix,
    parse_roster,
    parse_row,
)
from backend.services.intake.portraits import from_cv
from backend.services.intake.privacy import mask, mask_name
from backend.services.intake.reader import read_cv
from backend.services.intake.rows import CvFile, IntakeRow, flag_batch, login_email, match
from backend.services.plans import evidence as plan_evidence
from backend.services.plans.draft import Requirement, build_draft
from backend.services.plans.personalize import available_llm, plan_for_item

logger = logging.getLogger(__name__)

# Flags about the plan, not the person: cleared whenever the plan is rebuilt.
_PLAN_FLAGS = {IntakeFlag.ITEM_REJECTED, IntakeFlag.REQUIREMENT_BACKFILLED, IntakeFlag.NOT_PERSONALIZED}
# Flags recomputed from the roster when HR edits it.
_ROSTER_FLAGS = {
    IntakeFlag.MISSING_DECISION,
    IntakeFlag.POSSIBLE_REHIRE,
    IntakeFlag.UNKNOWN_MANAGER,
    IntakeFlag.FALLBACK_REQUIREMENT_SET,
    IntakeFlag.DUPLICATE,
}
_DECISION_COLUMNS = ("vi_tri", "phong_ban", "loai_hd")


@dataclass
class UploadedFile:
    filename: str
    data: bytes


# ---- Upload ----


async def create_batch(
    session: AsyncSession, user: AuthenticatedUser, *, roster: UploadedFile, cvs: list[UploadedFile]
) -> UUID:
    """Validate and store the batch; returns before any LLM work so HR sees the table at once."""
    settings = get_settings()
    if len(cvs) > settings.intake_max_cvs:
        raise DomainError(f"Tối đa {settings.intake_max_cvs} CV mỗi lô")
    for file in (roster, *cvs):
        if len(file.data) > settings.intake_max_file_bytes:
            raise DomainError(f"File '{file.filename}' vượt {settings.intake_max_file_bytes // (1024 * 1024)} MB")
    for cv in cvs:
        cv_suffix(cv.filename)  # 400 before anything is parsed or stored
    if len({cv.filename.lower() for cv in cvs}) != len(cvs):
        raise DomainError("Có hai file CV trùng tên trong lô")

    await intake_repo.purge_expired(session)
    rows = parse_roster(roster.data)
    if not rows:
        raise InvalidInputError("Excel không có dòng nào")
    readings = await asyncio.gather(*(asyncio.to_thread(read_cv, cv_suffix(cv.filename), cv.data) for cv in cvs))
    items = match(rows, [CvFile.from_text(cv.filename, result.text)
                         for cv, result in zip(cvs, readings, strict=True)])
    reading_by_name = {cv.filename.lower(): result for cv, result in zip(cvs, readings, strict=True)}
    for item in items:
        if item.cv:
            item.flags.update(reading_by_name[item.cv.filename.lower()].flags)

    wanted = (
        {i.email for i in items if i.email}
        | {i.login_email for i in items if i.login_email}
        | {(i.roster or {}).get("email_quan_ly") or "" for i in items}
    )
    logins, staff = await intake_repo.known_emails(session, wanted)
    flag_batch(items, existing_logins=logins, staff_emails=set(staff))

    cv_by_name = {cv.filename.lower(): cv for cv in cvs}
    stored = []
    for item in items:
        data = await _stored_item(session, item)
        if item.cv:
            # Face detection crops the portrait without storing the scanned CV page.
            photo = await asyncio.to_thread(from_cv, item.cv.filename, cv_by_name[item.cv.filename.lower()].data)
            if photo:
                data.update(photo=photo, photo_source="cv")
        data["flags"] = sorted(set(data["flags"]) | {IntakeFlag.HAS_PHOTO if data.get("photo") else IntakeFlag.NO_PHOTO})
        stored.append(data)
    return await intake_repo.create_batch(
        session, actor_user_id=user.user_id, roster_file=roster.filename, items=stored
    )


async def _stored_item(session: AsyncSession, item: IntakeRow) -> dict[str, Any]:
    flags = set(item.flags)
    cv_text = None
    if item.cv and item.cv.text:
        cv_text, injected = mask(mask_name(item.cv.text, (item.roster or {}).get("ho_ten")))
        if injected:
            flags.add(IntakeFlag.INSTRUCTION_LIKE_CONTENT)
    set_id, set_flags = await _requirement_set(session, item.roster, item.row_errors)
    flags |= set_flags
    plannable = item.roster is not None and not item.row_errors and set_id is not None
    return {
        "row_number": item.row_number,
        "roster": item.roster,
        "row_errors": item.row_errors,
        "cv_filename": item.cv.filename if item.cv else None,
        "match_method": item.match_method,
        "cv_text": cv_text,
        "requirement_set_id": set_id,
        "flags": sorted(flags),
        "status": IntakeItemStatus.UPLOADED if plannable else IntakeItemStatus.NEEDS_REVIEW,
    }


async def _requirement_set(
    session: AsyncSession, roster: dict | None, row_errors: dict
) -> tuple[UUID | None, set[str]]:
    if roster is None or row_errors:
        return None, set()
    found = await employees_repo.best_matching_requirement_set(
        session, position=roster["vi_tri"], department=roster["phong_ban"], contract_type=roster["loai_hd"]
    )
    if found is None:
        return None, {IntakeFlag.MISSING_DECISION}
    # Chỉ báo khi người này CHỈ nhận bộ chung. Bộ theo khoa để trống vị trí ("mọi vị trí trong khoa")
    # là bộ riêng thật — trước đây vẫn bị gắn cờ, nên gần như dòng nào cũng hiện "dự phòng".
    specific = found["position_specific"] or found["department_specific"]
    return found["id"], set() if specific else {IntakeFlag.FALLBACK_REQUIREMENT_SET}


# ---- Background planning ----


async def process_batch(
    batch_id: UUID,
    *,
    session_factory: Callable[[], AsyncSession] = Session,
    small: Any = None,
    large: Any = None,
) -> None:
    """Plan every `uploaded` row, a few at a time. Each row commits on its own, so HR sees rows
    appear one by one. ponytail: BackgroundTasks; chuyển sang bảng jobs + cron (SAD-greenfield
    §4.1) khi lô vượt vài trăm hoặc cần bền qua restart — hiện dòng kẹt được cứu bằng reprocess."""
    small = small or available_llm("small")
    large = large or available_llm("large")
    async with session_factory() as session:
        ids = await intake_repo.pending_item_ids(session, batch_id)
    limit = asyncio.Semaphore(get_settings().intake_concurrency)

    async def one(item_id: UUID) -> None:
        async with limit, session_factory() as session:
            await _plan_row(session, item_id, small=small, large=large)

    await asyncio.gather(*(one(item_id) for item_id in ids))
    async with session_factory() as session:
        await intake_repo.refresh_batch_status(session, batch_id)


async def _plan_row(session: AsyncSession, item_id: UUID, *, small: Any, large: Any) -> None:
    row = await intake_repo.claim(session, item_id)
    if row is None:  # someone else took it
        return
    requirements = await _requirements(session, row)
    try:
        result = await plan_for_item(
            small=small,
            large=large,
            roster=row["roster"],
            cv_text=row["cv_text"],
            requirements=requirements,
            # Called with the capability profile, so retrieval asks about this person's own work
            # too. No CV means no agent call and no retrieval: nothing would cite the evidence.
            evidence_fn=lambda profile: plan_evidence.gather(
                session, row["roster"], requirements, profile=profile
            ),
        )
        profile, draft, rejected, flags = result.profile.model_dump(), result.draft_items, result.rejected, result.flags
    except Exception:  # never leave a row half-planned: fall back to the requirements-only plan
        logger.exception("intake_plan_failed", extra={"intake_item_id": str(item_id)})
        await session.rollback()
        draft, rejected, _ = build_draft(requirements, None, ProposedPlan(items=[]))
        profile, flags = {}, {IntakeFlag.NOT_PERSONALIZED}
    await intake_repo.save_plan(session, item_id, profile=profile, draft_items=draft, rejected=rejected, flags=flags)


async def _requirements(session: AsyncSession, row: dict) -> list[Requirement]:
    """Requirements for one roster row: its own set plus every broader active set it falls under."""
    if row["requirement_set_id"] is None:
        return []
    roster = row["roster"]
    found = await employees_repo.matching_requirements(
        session, row["requirement_set_id"],
        position=roster["vi_tri"], department=roster["phong_ban"], contract_type=roster["loai_hd"],
    )
    return [Requirement.from_row(r) for r in found]


async def reprocess(session: AsyncSession, batch_id: UUID) -> int:
    """Rows stuck in 'extracting' (process restarted) go back to the queue; the route re-schedules."""
    await intake_repo.get_batch(session, batch_id)  # 404 when missing
    released = await intake_repo.release_stuck(session, batch_id)
    await intake_repo.refresh_batch_status(session, batch_id)
    return released


# ---- Review ----


async def get_batch(session: AsyncSession, batch_id: UUID) -> IntakeBatchOut:
    batch, rows = await intake_repo.get_batch(session, batch_id)
    set_ids = {r["requirement_set_id"] for r in rows if r["requirement_set_id"]}
    names = await employees_repo.requirement_set_names(session, set_ids) if set_ids else {}
    # One lookup per (set, vị trí, khoa, loại HĐ): a batch is mostly a few such groups.
    requirements: dict[tuple, list[Requirement]] = {}
    for row in rows:
        if _scope(row) not in requirements:
            requirements[_scope(row)] = await _requirements(session, row)
    items = [
        IntakeItemOut(
            **{name: row[name] for name in IntakeItemOut.model_fields if name in row},
            blocked=IntakeFlag.blocks(row["flags"], instruction_acknowledged=row["instruction_acknowledged"]),
            requirement_set=names.get(row["requirement_set_id"]),
            coverage=coverage(requirements[_scope(row)], row["draft_items"]),
        )
        for row in rows
    ]
    return IntakeBatchOut(**batch, items=items)


def _scope(row: dict) -> tuple:
    return (row["requirement_set_id"], *((row["roster"] or {}).get(column) for column in _DECISION_COLUMNS))


def coverage(requirements: list[Requirement], draft: list[dict] | None) -> list[CoverageEntry]:
    """Which draft item covers each requirement, and how — computed on read, never stored."""
    entries = []
    for requirement in requirements:
        index = next((i for i, item in enumerate(draft or []) if item.get("source_key") == requirement.key), None)
        how = None
        if index is not None:
            rationale = draft[index].get("rationale") or {}
            how = "backfilled" if rationale.get("backfilled") else rationale.get("mode") or CoverageMode.STANDARD.value
        entries.append(CoverageEntry(key=requirement.key, title=requirement.title, covered_by=index, how=how))
    return entries


async def patch_item(session: AsyncSession, batch_id: UUID, item_id: UUID, patch: IntakeItemPatch) -> bool:
    """Apply one HR action. Returns True when the row must be (re)planned in the background."""
    row = await intake_repo.get_item(session, batch_id, item_id)
    if row["status"] in (IntakeItemStatus.CREATED, IntakeItemStatus.REJECTED):
        raise ConflictError("Dòng đã được tạo hoặc đã loại, không sửa được nữa")
    flags = set(row["flags"])
    replan = False

    if patch.action == "acknowledge_cv":
        changes: dict[str, Any] = {"flags": sorted(flags - {"cv_ocr_low_confidence"} | {"cv_ocr_reviewed"})}
    elif patch.action == "acknowledge_instruction":
        changes = {"instruction_acknowledged": True}
    elif patch.action == "reject":
        changes = {"status": IntakeItemStatus.REJECTED, "cv_text": None, "profile": None}
    elif patch.action == "regenerate":
        _require_plannable(row)
        changes = _replan(flags)
        replan = True
    elif patch.action == "requirements_only":
        _require_plannable(row)
        draft, _, _ = build_draft(await _requirements(session, row), None, ProposedPlan(items=[]))
        changes = {
            "draft_items": draft,
            "rejected_items": [],
            "flags": sorted(flags - _PLAN_FLAGS),
            "status": IntakeItemStatus.NEEDS_REVIEW,
        }
    elif patch.action == "draft_items":
        if patch.draft_items is None or row["draft_items"] is None:
            raise InvalidInputError("Cần draft_items, và dòng phải đã có lộ trình nháp")
        changes = {"draft_items": _hr_edit(row["draft_items"], patch.draft_items)}
    else:  # roster
        changes, replan = await _roster_edit(session, row, patch.roster or {}, flags)

    await intake_repo.update_item(session, batch_id, item_id, changes)
    if patch.action in ("roster", "reject"):
        await _recompute_duplicates(session, batch_id)
    await intake_repo.refresh_batch_status(session, batch_id)
    return replan


def _require_plannable(row: dict) -> None:
    if row["roster"] is None or row["row_errors"] or row["requirement_set_id"] is None:
        raise ConflictError("Dòng còn thiếu quyết định tuyển dụng; sửa thông tin trước khi lập lộ trình")


def _replan(flags: set[str]) -> dict[str, Any]:
    return {
        "status": IntakeItemStatus.UPLOADED,
        "draft_items": None,
        "rejected_items": [],
        "flags": sorted(flags - _PLAN_FLAGS),
    }


def _hr_edit(current: list[dict], edited: list[DraftItem]) -> list[dict]:
    """HR may change anything except the mandatory requirements themselves (spec plan-personalization)."""
    locked = {i["source_key"]: i for i in current if i.get("origin") == PlanItemOrigin.REQUIREMENT}
    result, seen = [], set()
    for item in edited:
        data = item.model_dump(mode="json")
        if item.origin == PlanItemOrigin.REQUIREMENT:
            original = locked.get(item.source_key)
            if original is None or item.source_key in seen:
                raise ConflictError("requirement_item_locked: mục yêu cầu bắt buộc không khớp lộ trình gốc")
            seen.add(item.source_key)
            if any(data[k] != original.get(k) for k in ("title", "verify_by", "required", "deadline_event")):
                raise ConflictError("requirement_item_locked: chỉ sửa được hạn và mô tả của mục bắt buộc")
        elif item.origin == PlanItemOrigin.AGENT and (item.required or item.verify_by != "self"):
            data["origin"] = PlanItemOrigin.HR.value  # HR took ownership of a mandatory agent item
        result.append(data)
    if seen != set(locked):
        raise ConflictError(
            "requirement_item_locked: không xoá được mục yêu cầu bắt buộc — ngoại lệ chính sách "
            "đi qua luồng yêu cầu ngoại lệ"
        )
    return result


async def _roster_edit(
    session: AsyncSession, row: dict, values: dict[str, Any], flags: set[str]
) -> tuple[dict[str, Any], bool]:
    unknown = set(values) - set(REQUIRED_COLUMNS + OPTIONAL_COLUMNS)
    if unknown:
        raise InvalidInputError(f"Cột không có trong mẫu Excel: {sorted(unknown)}")
    roster = {**(row["roster"] or {}), **values}
    parsed = parse_row(row["row_number"] or 0, roster)
    logins, staff = await intake_repo.known_emails(
        session,
        {
            parsed.values.get("email_ca_nhan") or "",
            parsed.values.get("email_quan_ly") or "",
            login_email(parsed.values) or "",
        },
    )
    probe = IntakeRow(row_number=row["row_number"], roster=parsed.values, row_errors=parsed.errors)
    flag_batch([probe], existing_logins=logins, staff_emails=set(staff))
    set_id, set_flags = await _requirement_set(session, parsed.values, parsed.errors)
    new_flags = (flags - _ROSTER_FLAGS) | probe.flags | set_flags
    if parsed.errors:
        new_flags.add(IntakeFlag.MISSING_DECISION)
    changes: dict[str, Any] = {
        "roster": parsed.values,
        "row_errors": parsed.errors,
        "requirement_set_id": set_id,
        "flags": sorted(new_flags),
    }
    decisions_changed = any((row["roster"] or {}).get(c) != parsed.values.get(c) for c in _DECISION_COLUMNS)
    plannable = not parsed.errors and set_id is not None
    if plannable and (decisions_changed or row["draft_items"] is None):
        changes |= _replan(new_flags)
        return changes, True
    if not plannable:
        changes |= {"status": IntakeItemStatus.NEEDS_REVIEW, "draft_items": None}
    return changes, False


async def _recompute_duplicates(session: AsyncSession, batch_id: UUID) -> None:
    """`duplicate` depends on the other rows, so a roster edit or a rejected row can clear it elsewhere."""
    _, rows = await intake_repo.get_batch(session, batch_id)
    live = [r for r in rows if r["status"] not in (IntakeItemStatus.REJECTED, IntakeItemStatus.CREATED)]
    probes = [IntakeRow(row_number=r["row_number"], roster=r["roster"]) for r in live]
    flag_batch(probes, existing_logins=set(), staff_emails=set())
    for row, probe in zip(live, probes, strict=True):
        is_duplicate = IntakeFlag.DUPLICATE in probe.flags
        if is_duplicate != (IntakeFlag.DUPLICATE in row["flags"]):
            flags = set(row["flags"]) - {IntakeFlag.DUPLICATE} | ({IntakeFlag.DUPLICATE} if is_duplicate else set())
            await intake_repo.update_item(session, batch_id, row["id"], {"flags": sorted(flags)})


# ---- Create ----


async def commit_batch(session: AsyncSession, user: AuthenticatedUser, batch_id: UUID) -> list[CommitRowResult]:
    """Create every ready row, one transaction each. One failing row never stops the others.

    Mỗi login mới nhận một mật khẩu ngẫu nhiên riêng (`generate_initial_password`),
    hash bcrypt riêng từng người. Plaintext đi kèm email chào mừng gửi ngay sau commit;
    response vẫn giữ một bản cho HR hỗ trợ khi mail lỗi. Server không lưu plaintext ở đâu.
    """
    _, rows = await intake_repo.get_batch(session, batch_id)
    results = []
    for row in rows:
        if row["status"] == IntakeItemStatus.CREATED:
            results.append(
                CommitRowResult(item_id=row["id"], status="already_created", employee_id=row["created_employee_id"])
            )
            continue
        if row["status"] != IntakeItemStatus.NEEDS_REVIEW:
            continue
        if row["draft_items"] is None or IntakeFlag.blocks(
            row["flags"], instruction_acknowledged=row["instruction_acknowledged"]
        ):
            results.append(CommitRowResult(item_id=row["id"], status="blocked"))
            continue
        password = generate_initial_password()
        password_hash = await asyncio.to_thread(hash_password, password)  # bcrypt is slow; keep the loop free
        results.append(await _commit_one(session, user, batch_id, row["id"], password, password_hash))
    await intake_repo.refresh_batch_status(session, batch_id)
    return results


async def _commit_one(
    session: AsyncSession,
    user: AuthenticatedUser,
    batch_id: UUID,
    item_id: UUID,
    password: str,
    password_hash: str,
) -> CommitRowResult:
    try:
        result = await intake_repo.commit_item(
            session, batch_id=batch_id, item_id=item_id, actor_user_id=user.user_id, password_hash=password_hash
        )
    except IntegrityError:
        logger.warning("intake_commit_conflict", extra={"intake_item_id": str(item_id)}, exc_info=True)
        return CommitRowResult(item_id=item_id, status="error", error="Email đã có tài khoản hoặc dữ liệu trùng")
    except DomainError as exc:
        return CommitRowResult(item_id=item_id, status="error", error=exc.message)
    if result.already_created:
        return CommitRowResult(item_id=item_id, status="already_created", employee_id=result.employee_id)
    return CommitRowResult(
        item_id=item_id,
        status="created",
        employee_id=result.employee_id,
        login_email=result.login_email,
        initial_password=password,
    )
