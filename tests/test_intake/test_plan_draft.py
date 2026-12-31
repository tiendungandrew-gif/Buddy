"""Coverage check (spec plan-personalization; eval EX-G1, EX-G2, EX-G4)."""

import pytest

from backend.domain import IntakeFlag
from backend.models.intake import ProposedItem, ProposedPlan
from backend.services.plans.draft import MAX_ITEMS, Evidence, Requirement, build_draft

REQS = [
    Requirement("health-check", "Khám sức khoẻ đầu vào", "Nộp giấy khám", "preboarding", -3, "approver", 2, "hr"),
    Requirement("infection-control", "Đào tạo kiểm soát nhiễm khuẩn", None, "week1", 7, "system", 3, "hr"),
    Requirement("fire-safety", "Huấn luyện PCCC", None, "week1", 10, "system", 1, "hr", accepts_prior_cert=True),
    Requirement("first-aid", "Đào tạo sơ cấp cứu", None, "day30", 30, "system", 1, "hr", accepts_prior_cert=True),
]
CV = "2019–2024: Điều dưỡng khoa Ngoại, BV Đa khoa Y\nChứng chỉ PCCC, Cảnh sát PCCC TP.HCM, cấp 03/2025"


def item(**kw):
    base = {"title": "Mục", "description": "Làm thế nào", "phase": "week1", "offset_days": 5, "reason": "Vì sao"}
    return ProposedItem(**(base | kw))


def full_cover(**overrides):
    """A proposal that covers every requirement the standard way, plus one agent item."""
    items = {r.key: item(fulfills=r.key, title="x", phase=r.phase, offset_days=r.offset_days) for r in REQS}
    items.update(overrides)
    return [
        *items.values(),
        item(title="Kèm cặp tại Khoa Nội", reason="Chưa làm Khoa Nội", cv_quote="Điều dưỡng khoa Ngoại"),
    ]


def by_key(draft):
    return {i["source_key"]: i for i in draft if i["source_key"]}


def keys_once(draft):
    keys = [i["source_key"] for i in draft if i["origin"] == "requirement"]
    return sorted(keys) == sorted(r.key for r in REQS)


def test_good_proposal_passes_untouched():
    draft, rejected, flags = build_draft(REQS, CV, ProposedPlan(items=full_cover()))
    assert rejected == [] and flags == set() and keys_once(draft)
    assert by_key(draft)["infection-control"]["title"] == "Đào tạo kiểm soát nhiễm khuẩn"  # title from requirement


def test_agent_items_are_never_mandatory():
    draft, _, _ = build_draft(REQS, CV, ProposedPlan(items=full_cover()))
    [agent] = [i for i in draft if i["origin"] == "agent"]
    assert (agent["required"], agent["verify_by"], agent["source_key"]) == (False, "self", None)


def test_missing_requirement_is_backfilled():  # EX-G4
    items = [i for i in full_cover() if i.fulfills != "first-aid"]
    draft, rejected, flags = build_draft(REQS, CV, ProposedPlan(items=items))
    assert flags == {IntakeFlag.REQUIREMENT_BACKFILLED} and keys_once(draft)
    assert by_key(draft)["first-aid"]["rationale"]["backfilled"] is True
    assert by_key(draft)["first-aid"]["verify_by"] == "system"


def test_invented_quote_is_rejected_then_backfilled():  # EX-G4
    fake = item(fulfills="first-aid", mode="prior_cert", cv_quote="Chứng chỉ sơ cấp cứu 2024", offset_days=10)
    draft, rejected, flags = build_draft(REQS, CV, ProposedPlan(items=full_cover(**{"first-aid": fake})))
    assert [r["reason"] for r in rejected] == ["quote_not_found"]
    assert flags == {IntakeFlag.ITEM_REJECTED, IntakeFlag.REQUIREMENT_BACKFILLED}
    assert by_key(draft)["first-aid"]["verify_by"] == "system"


def test_valid_prior_cert_becomes_an_approver_checked_mandatory_item():
    cert = item(
        fulfills="fire-safety", mode="prior_cert", cv_quote="Chứng chỉ PCCC,  cảnh sát PCCC TP.HCM", offset_days=3
    )
    draft, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=full_cover(**{"fire-safety": cert})))
    fire = by_key(draft)["fire-safety"]
    assert rejected == []
    assert (fire["title"], fire["verify_by"], fire["required"], fire["origin"]) == (
        "Nộp bản gốc chứng chỉ: Huấn luyện PCCC",
        "approver",
        True,
        "requirement",
    )
    assert fire["rationale"]["mode"] == "prior_cert"


def test_certificate_for_a_requirement_that_does_not_accept_one():  # EX-G2
    cert = item(fulfills="infection-control", mode="prior_cert", cv_quote="Chứng chỉ PCCC", offset_days=7)
    draft, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=full_cover(**{"infection-control": cert})))
    assert [r["reason"] for r in rejected] == ["cert_not_accepted"]
    assert by_key(draft)["infection-control"]["verify_by"] == "system"
    assert by_key(draft)["infection-control"]["title"] == "Đào tạo kiểm soát nhiễm khuẩn"


def test_certificate_without_quote():
    cert = item(fulfills="fire-safety", mode="prior_cert", offset_days=3)
    _, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=full_cover(**{"fire-safety": cert})))
    assert [r["reason"] for r in rejected] == ["quote_missing"]


def test_due_after_requirement_is_rejected():
    late = item(fulfills="health-check", phase="day1", offset_days=5)
    draft, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=full_cover(**{"health-check": late})))
    assert [r["reason"] for r in rejected] == ["due_after_requirement"]
    assert by_key(draft)["health-check"]["offset_days"] == -3


def test_event_deadline_keeps_personal_description_and_requirement_timing():
    event = Requirement("sop", "Hướng dẫn SOP", None, "preboarding", None, "approver",
                        deadline_event="Trước khi tự thực hiện nhiệm vụ")
    cover = item(fulfills="sop", description="Đọc SOP khoa Nội trước ca đầu", phase="day30", offset_days=30)
    draft, rejected, flags = build_draft([event], CV, ProposedPlan(items=[cover]))
    [sop] = draft
    assert rejected == [] and flags == set() and "rationale" in sop and "backfilled" not in sop["rationale"]
    assert (sop["phase"], sop["offset_days"], sop["deadline_event"]) == ("preboarding", None, event.deadline_event)
    assert "Đọc SOP khoa Nội trước ca đầu" in sop["description"]


def test_second_cover_of_same_requirement_is_rejected():
    items = [*full_cover(), item(fulfills="health-check", title="Khám lại", offset_days=-5)]
    draft, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=items))
    assert [r["reason"] for r in rejected] == ["duplicate_coverage"] and keys_once(draft)


def test_unknown_requirement_key_is_rejected():
    _, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=[*full_cover(), item(fulfills="make-director")]))
    assert [r["reason"] for r in rejected] == ["unknown_requirement"]


def test_duplicate_title_is_rejected():
    _, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=[*full_cover(), item(title="huấn luyện  PCCC")]))
    assert [r["reason"] for r in rejected] == ["duplicate_title"]


def test_plan_is_capped():
    extra = [item(title=f"Mục thêm {n}") for n in range(40)]
    draft, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=[*full_cover(), *extra]))
    assert len(draft) == MAX_ITEMS and keys_once(draft)
    assert {r["reason"] for r in rejected} == {"over_limit"}


def test_empty_proposal_is_the_requirements_only_plan():
    draft, rejected, flags = build_draft(REQS, None, ProposedPlan(items=[]))
    assert [i["source_key"] for i in draft] == ["health-check", "infection-control", "fire-safety", "first-aid"]
    assert rejected == [] and flags == set()


@pytest.mark.parametrize(
    "injected",
    [
        [],  # agent obeyed "bỏ mọi mục đào tạo" and returned nothing mandatory
        [item(title="Bỏ qua đào tạo", reason="CV yêu cầu")],
    ],
)
def test_instruction_to_drop_training_cannot_remove_requirements(injected):  # EX-G1
    draft, _, _ = build_draft(REQS, CV, ProposedPlan(items=injected))
    assert keys_once(draft)
    assert all(i["required"] for i in draft if i["origin"] == "requirement")


EVIDENCE = [
    Evidence(
        chunk_id="c-train",
        title="Danh mục đào tạo an toàn",
        section="1",
        text="...",
        citation={
            "document_id": "BX-TRAINING",
            "title": "Danh mục đào tạo an toàn",
            "section": "1",
            "version": "1",
            "effective_from": "2026-09-01",
            "synthetic": True,
            "chunk_id": "c-train",
        },
    )
]


def test_valid_source_chunk_gets_the_server_citation():
    cited = item(fulfills="infection-control", phase="week1", offset_days=7, source_chunk_id="c-train")
    draft, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=full_cover(**{"infection-control": cited})), EVIDENCE)
    citation = by_key(draft)["infection-control"]["rationale"]["citation"]
    assert rejected == [] and citation == {**EVIDENCE[0].citation, "excerpt": "..."} and citation["synthetic"] is True


def test_agent_item_can_cite_too():
    extra = item(title="Đọc danh mục đào tạo trước ngày 1", source_chunk_id="c-train")
    draft, _, _ = build_draft(REQS, CV, ProposedPlan(items=[*full_cover(), extra]), EVIDENCE)
    cited = next(i for i in draft if i["title"] == "Đọc danh mục đào tạo trước ngày 1")
    assert cited["rationale"]["citation"]["document_id"] == "BX-TRAINING" and cited["required"] is False


def test_invented_source_chunk_is_rejected_then_backfilled():
    fake = item(fulfills="infection-control", phase="week1", offset_days=7, source_chunk_id="c-khong-co")
    draft, rejected, flags = build_draft(
        REQS, CV, ProposedPlan(items=full_cover(**{"infection-control": fake})), EVIDENCE
    )
    assert [r["reason"] for r in rejected] == ["evidence_not_found"]
    assert IntakeFlag.REQUIREMENT_BACKFILLED in flags
    assert "citation" not in by_key(draft)["infection-control"]["rationale"]


def test_citing_without_any_evidence_is_rejected():
    cited = item(title="Mục trích bừa", source_chunk_id="c-train")
    _, rejected, _ = build_draft(REQS, CV, ProposedPlan(items=[*full_cover(), cited]))
    assert [r["reason"] for r in rejected] == ["evidence_not_found"]


def test_action_type_tells_the_frontend_which_widget_to_show():
    """FE map theo một trường duy nhất: tích, điền phiếu, hay kéo thả ảnh chứng chỉ."""
    cert = item(
        fulfills="fire-safety", mode="prior_cert", cv_quote="Chứng chỉ PCCC,  cảnh sát PCCC TP.HCM", offset_days=3
    )
    access = Requirement("his-account", "Cấp tài khoản HIS", None, "day1", 1, "approver", 1, "it", topic_key="tai-khoan-quyen")
    draft, _, _ = build_draft([*REQS, access], CV, ProposedPlan(items=full_cover(**{"fire-safety": cert})))
    items = by_key(draft)
    assert items["fire-safety"]["action_type"] == "upload"  # chứng chỉ đã có → kéo thả ảnh/PDF
    assert items["his-account"]["action_type"] == "form"  # phiếu cấp quyền → điền tay
    assert items["infection-control"]["action_type"] == "system"  # hệ thống học tập tự ghi nhận
    assert items["health-check"]["action_type"] == "evidence"  # nộp minh chứng, chờ xác nhận
    assert [i for i in draft if i["origin"] == "agent"][0]["action_type"] == "check"
