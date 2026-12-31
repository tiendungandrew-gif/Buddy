"""Turn the agent's proposed plan into a draft that provably covers every mandatory requirement.

Pure function, no DB, no LLM (design D9). This is the one place that decides which items
are mandatory and how they are verified; the agent's output has no field for either.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from backend.domain import (
    ActionType,
    CoverageMode,
    IntakeFlag,
    OnboardingPhase,
    PlanItemOrigin,
    RejectReason,
    VerifyBy,
)
from backend.models.intake import ProposedItem, ProposedPlan
from backend.services.plans.guidance import detailed_guidance

MAX_ITEMS = 25
_PHASE_ORDER = {phase.value: index for index, phase in enumerate(OnboardingPhase)}


@dataclass(frozen=True)
class Evidence:
    """One retrieved process chunk offered to the agent; `citation` is attached by the server."""

    chunk_id: str
    title: str
    section: str | None
    text: str
    citation: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0


@dataclass(frozen=True)
class Requirement:
    key: str
    title: str
    description: str | None
    phase: str
    offset_days: int | None
    verify_by: str
    weight: int = 1
    owner_role: str | None = None
    accepts_prior_cert: bool = False
    topic_key: str | None = None
    sort_order: int = 0
    # Which source document this requirement was extracted from, and the sentence that says so.
    source_document_id: str | None = None
    source_document_title: str | None = None
    source_quote: str | None = None
    deadline_event: str | None = None

    @classmethod
    def from_row(cls, row: Any) -> "Requirement":
        return cls(**{name: row.get(name) for name in cls.__dataclass_fields__})


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


# Models wrap a copied line in bullets, quotation marks or an ellipsis. The core must still be
# verbatim; dropping the entry over a leading "•" only loses a real CV fact, and with it a
# personal item the plan would have been built on.
_QUOTE_EDGE = " \t\r\n.,;:…\"'“”«»•*-–—"


def quote_in(cv_text: str | None, quote: str) -> bool:
    """The quote is really in the CV (ignoring whitespace, case and edge punctuation)."""
    trimmed = quote.strip(_QUOTE_EDGE)
    return bool(cv_text) and bool(trimmed) and _squash(trimmed) in _squash(cv_text)


def build_draft(
    requirements: list[Requirement], cv_text: str | None, proposed: ProposedPlan, evidence: list[Evidence] = ()
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    """Returns (draft_items, rejected, flags). Every requirement appears exactly once in the draft.

    `ProposedPlan(items=[])` yields the requirements-only plan used when the LLM fails or HR
    asks for it; that path is expected, so it does not raise `requirement_backfilled`.
    """
    by_key = {r.key: r for r in requirements}
    covering: dict[str, dict[str, Any]] = {}
    agent_items: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    titles = {_squash(r.title) for r in requirements}

    def reject(item: ProposedItem, reason: RejectReason) -> None:
        rejected.append({"item": item.model_dump(mode="json"), "reason": reason.value})

    citations = {e.chunk_id: {**e.citation, "excerpt": e.text} for e in evidence}  # excerpt = HR preview
    for item in proposed.items:
        if item.source_chunk_id and item.source_chunk_id not in citations:
            reject(item, RejectReason.EVIDENCE_NOT_FOUND)  # the agent cited a chunk it was never given
            continue
        if item.cv_quote and not quote_in(cv_text, item.cv_quote):
            reject(item, RejectReason.QUOTE_NOT_FOUND)
            continue
        requirement = by_key.get(item.fulfills) if item.fulfills else None
        if item.fulfills and requirement is None:
            reject(item, RejectReason.UNKNOWN_REQUIREMENT)
        elif requirement is not None:
            reason = _coverage_problem(item, requirement, covering)
            if reason:
                reject(item, reason)
            else:
                covering[requirement.key] = _with_citation(_covering_item(item, requirement), item, citations)
        elif item.mode == CoverageMode.PRIOR_CERT:
            reject(item, RejectReason.UNKNOWN_REQUIREMENT)  # a certificate must stand in for a requirement
        elif _squash(item.title) in titles:
            reject(item, RejectReason.DUPLICATE_TITLE)
        else:
            titles.add(_squash(item.title))
            agent_items.append(_with_citation(_agent_item(item), item, citations))

    room = max(0, MAX_ITEMS - len(requirements))
    for item in agent_items[room:]:
        rejected.append({"item": item, "reason": RejectReason.OVER_LIMIT.value})
    agent_items = agent_items[:room]

    flags: set[str] = set()
    missing = [r for r in requirements if r.key not in covering]
    for requirement in missing:
        covering[requirement.key] = _standard_item(requirement)
    if missing and proposed.items:
        flags.add(IntakeFlag.REQUIREMENT_BACKFILLED)
    if rejected:
        flags.add(IntakeFlag.ITEM_REJECTED)

    draft = sorted([*covering.values(), *agent_items], key=_schedule_order)
    for draft_item in draft:
        draft_item["description"] = detailed_guidance(draft_item)
    keys = [i["source_key"] for i in draft if i["origin"] == PlanItemOrigin.REQUIREMENT]
    assert sorted(keys) == sorted(by_key), "mỗi yêu cầu bắt buộc phải xuất hiện đúng một lần"
    return draft, rejected, flags


def _coverage_problem(item: ProposedItem, requirement: Requirement, covering: dict) -> RejectReason | None:
    if requirement.key in covering:
        return RejectReason.DUPLICATE_COVERAGE
    if requirement.offset_days is not None and item.offset_days > requirement.offset_days:
        return RejectReason.DUE_AFTER_REQUIREMENT
    if item.mode == CoverageMode.PRIOR_CERT:
        if not requirement.accepts_prior_cert:
            return RejectReason.CERT_NOT_ACCEPTED
        if not item.cv_quote:
            return RejectReason.QUOTE_MISSING
    return None


def _with_citation(draft_item: dict[str, Any], item: ProposedItem, citations: dict[str, dict]) -> dict[str, Any]:
    """The server copies the citation from the retrieved chunk's metadata; nothing the model wrote."""
    if item.source_chunk_id:
        draft_item["rationale"] = {**draft_item["rationale"], "citation": dict(citations[item.source_chunk_id])}
    return draft_item


def action_type_for(verify_by: str, topic_key: str | None, mode: str | None = None) -> str:
    """Thao tác người mới phải làm để đóng mục — quyết định một lần ở server, FE chỉ map sang widget.

    Chứng chỉ đã có thắng mọi suy luận khác, phiếu cấp quyền là điền tay,
    điểm trên hệ thống học tập không cần nộp gì.
    """
    if mode == CoverageMode.PRIOR_CERT:
        return ActionType.UPLOAD.value
    if topic_key == "tai-khoan-quyen":
        return ActionType.FORM.value
    if verify_by == VerifyBy.SYSTEM:
        return ActionType.SYSTEM.value
    if verify_by == VerifyBy.APPROVER:
        return ActionType.EVIDENCE.value
    return ActionType.CHECK.value


def _requirement_base(requirement: Requirement) -> dict[str, Any]:
    return {
        "source_key": requirement.key,
        "origin": PlanItemOrigin.REQUIREMENT.value,
        "title": requirement.title,
        "description": requirement.description,
        "phase": requirement.phase,
        "offset_days": requirement.offset_days,
        "deadline_event": requirement.deadline_event,
        "owner_role": requirement.owner_role,
        "verify_by": requirement.verify_by,
        "action_type": action_type_for(requirement.verify_by, requirement.topic_key),
        "required": True,
        "weight": requirement.weight,
        "topic_key": requirement.topic_key,
        "sort_order": requirement.sort_order,
    }


def _requirement_source(requirement: Requirement) -> dict[str, Any] | None:
    """Vì sao mục này bắt buộc: tài liệu và câu đã được kiểm lúc nạp bộ yêu cầu.

    Khác `citation` (bằng chứng agent trích để viết hướng dẫn riêng): đây là căn cứ của chính
    nghĩa vụ, do người duyệt bộ yêu cầu chịu trách nhiệm, không phải do agent chọn.
    """
    if not requirement.source_document_id:
        return None
    return {
        "document_id": requirement.source_document_id,
        "title": requirement.source_document_title,
        "quote": requirement.source_quote,
    }


def _covering_item(item: ProposedItem, requirement: Requirement) -> dict[str, Any]:
    """Title, verify_by and required come from the requirement; the agent contributes a description
    written for this person and, for day deadlines, timing never later than the requirement.
    An event deadline cannot be compared with a day offset, so its timing stays the requirement's."""
    timing = {} if requirement.deadline_event else {"phase": item.phase.value, "offset_days": item.offset_days}
    result = _requirement_base(requirement) | timing | {
        "description": item.description or requirement.description,
        "rationale": {
            "reason": item.reason,
            "cv_quote": item.cv_quote,
            "mode": item.mode.value,
            "requirement_source": _requirement_source(requirement),
        },
    }
    if item.mode == CoverageMode.PRIOR_CERT:
        result["title"] = f"Nộp bản gốc chứng chỉ: {requirement.title}"
        result["verify_by"] = VerifyBy.APPROVER.value
        result["action_type"] = action_type_for(VerifyBy.APPROVER.value, requirement.topic_key, item.mode.value)
    return result


def _standard_item(requirement: Requirement) -> dict[str, Any]:
    return _requirement_base(requirement) | {
        "rationale": {
            "reason": "Yêu cầu bắt buộc của vị trí",
            "backfilled": True,
            "requirement_source": _requirement_source(requirement),
        },
    }


def _agent_item(item: ProposedItem) -> dict[str, Any]:
    return {
        "source_key": None,
        "origin": PlanItemOrigin.AGENT.value,
        "title": item.title,
        "description": item.description,
        "phase": item.phase.value,
        "offset_days": item.offset_days,
        "owner_role": item.owner_role,
        "verify_by": VerifyBy.SELF.value,
        "action_type": ActionType.CHECK.value,  # mục tự đề xuất luôn là tự tích
        "required": False,
        "weight": 1,
        "topic_key": None,
        "sort_order": 1000,
        "rationale": {"reason": item.reason, "cv_quote": item.cv_quote},
    }


def _schedule_order(item: dict[str, Any]) -> tuple:
    return (_PHASE_ORDER.get(item["phase"], 99), item["offset_days"] if item["offset_days"] is not None else 0,
            item["sort_order"], item["title"])
