"""LLM calls around the coverage check, with a fake LLM (spec plan-personalization: trích hồ sơ, đường lùi)."""

import asyncio

import pytest

from backend.domain import IntakeFlag
from backend.models.intake import CapabilityProfile, Certificate, Interest, ProposedItem, ProposedPlan
from backend.services.plans import personalize
from backend.services.plans.draft import Evidence
from backend.services.plans.personalize import extract_profile, generate_plan, plan_for_item

from .test_plan_draft import REQS

CV = "2019–2024: Điều dưỡng khoa Ngoại, BV Đa khoa Y\nChứng chỉ PCCC, Cảnh sát PCCC TP.HCM, cấp 03/2025"
ROSTER = {
    "ho_ten": "Nguyễn Văn Nam",
    "email_ca_nhan": "nam@gmail.com",
    "vi_tri": "Điều dưỡng",
    "phong_ban": "Khoa Nội",
    "loai_hd": "probation",
    "ca_lam": "office",
    "ngay_bat_dau": "2026-10-01",
}


class FakeLLM:
    """Returns queued results; an Exception is raised, "hang" never answers."""

    def __init__(self, *results):
        self.results, self.calls = list(results), []

    def with_structured_output(self, schema):
        return self

    async def ainvoke(self, messages):
        self.calls.append(messages)
        result = self.results.pop(0)
        if result == "hang":
            await asyncio.sleep(3600)
        if isinstance(result, Exception):
            raise result
        return result


def plan(*items):
    return ProposedPlan(items=list(items))


@pytest.mark.asyncio
async def test_invented_certificate_is_dropped_from_the_profile():
    llm = FakeLLM(
        CapabilityProfile(
            certificates=[
                Certificate(name="PCCC", cv_quote="Chứng chỉ PCCC, Cảnh sát PCCC TP.HCM, cấp 03/2025"),
                Certificate(name="An toàn người bệnh", cv_quote="Chứng chỉ an toàn người bệnh 2024"),
            ]
        )
    )
    profile = await extract_profile(llm, CV)
    assert [c.name for c in profile.certificates] == ["PCCC"]


@pytest.mark.asyncio
async def test_cv_text_is_data_in_the_user_message_never_the_system_prompt():
    llm = FakeLLM(CapabilityProfile())
    await extract_profile(llm, CV)
    system, user = llm.calls[0]
    assert "Chứng chỉ PCCC" not in system.content and "Chứng chỉ PCCC" in user.content


@pytest.mark.asyncio
async def test_plan_request_carries_no_cv_text_and_no_identity():
    llm = FakeLLM(plan())
    await generate_plan(llm, ROSTER, CapabilityProfile(), REQS)
    sent = llm.calls[0][1].content
    assert "Nguyễn Văn Nam" not in sent and "nam@gmail.com" not in sent and "BV Đa khoa Y" not in sent
    assert "fire-safety" in sent and "Điều dưỡng" in sent


@pytest.mark.asyncio
async def test_no_cv_skips_the_agent_and_plans_requirements_only():
    """Không có CV thì không có dữ kiện cá nhân nào: không gọi LLM, chỉ mục chuẩn của vị trí."""
    small, large = (
        FakeLLM(),
        FakeLLM(
            plan(ProposedItem(title="Gặp mentor", description="d", phase="day1", offset_days=0, reason="Làm quen"))
        ),
    )
    result = await plan_for_item(small=small, large=large, roster=ROSTER, cv_text=None, requirements=REQS)
    assert small.calls == [] and large.calls == []
    assert [i["source_key"] for i in result.draft_items] == [r.key for r in REQS]
    assert all(i["origin"] == "requirement" for i in result.draft_items)
    assert IntakeFlag.NOT_PERSONALIZED in result.flags


@pytest.mark.asyncio
async def test_llm_timeout_falls_back_to_requirements_only(monkeypatch):
    monkeypatch.setattr(personalize.get_settings(), "llm_timeout_seconds", 0.01)
    small, large = FakeLLM(CapabilityProfile()), FakeLLM("hang", "hang")
    result = await plan_for_item(small=small, large=large, roster=ROSTER, cv_text=CV, requirements=REQS)
    assert len(large.calls) == 2  # one retry
    assert result.flags == {IntakeFlag.NOT_PERSONALIZED}
    assert [i["source_key"] for i in result.draft_items] == [r.key for r in REQS]


@pytest.mark.asyncio
async def test_llm_error_falls_back_too():
    small = FakeLLM(RuntimeError("rate limited"), RuntimeError("rate limited"))
    result = await plan_for_item(small=small, large=FakeLLM(), roster=ROSTER, cv_text=CV, requirements=REQS)
    assert result.flags == {IntakeFlag.NOT_PERSONALIZED} and len(result.draft_items) == len(REQS)


EVIDENCE = [
    Evidence(
        chunk_id="c-start",
        title="Tiếp nhận ngày đầu",
        section="1",
        text="Ngày đầu đến bàn tiếp nhận A lúc 08:00, gặp SIM-HR.",
        citation={"document_id": "BX-START", "source_uri": "simulation://BX/BX-START", "synthetic": True},
    )
]


@pytest.mark.asyncio
async def test_evidence_is_sent_as_text_only_and_adds_the_citation_rule():
    llm = FakeLLM(plan())
    await generate_plan(llm, ROSTER, CapabilityProfile(), REQS, EVIDENCE)
    sent = llm.calls[0][1].content
    assert '"bang_chung"' in sent and "c-start" in sent and "bàn tiếp nhận A" in sent
    assert "simulation://" not in sent and "synthetic" not in sent  # source metadata stays server-side
    assert "source_chunk_id" in llm.calls[0][0].content


@pytest.mark.asyncio
async def test_without_evidence_the_request_is_unchanged():
    with_empty, without = FakeLLM(plan()), FakeLLM(plan())
    await generate_plan(with_empty, ROSTER, CapabilityProfile(), REQS, [])
    await generate_plan(without, ROSTER, CapabilityProfile(), REQS)
    assert [m.content for m in with_empty.calls[0]] == [m.content for m in without.calls[0]]
    assert "bang_chung" not in without.calls[0][1].content and "source_chunk_id" not in without.calls[0][0].content


@pytest.mark.asyncio
async def test_interests_survive_but_private_life_attributes_do_not():
    """Sở thích là nguyên liệu của mục hoà nhập; tôn giáo/chính trị thì không, dù CV có nêu."""
    cv = (
        "Sở thích: chơi cầu lông, chơi guitar\n"
        "Hoạt động: tình nguyện Mùa hè xanh 2021\n"
        "Là đảng viên từ 2019; sinh hoạt tại nhà thờ Tân Định mỗi Chủ nhật"
    )
    llm = FakeLLM(
        CapabilityProfile(
            interests=[
                Interest(name="Cầu lông", cv_quote="Sở thích: chơi cầu lông, chơi guitar"),
                Interest(name="Tình nguyện", cv_quote="Hoạt động: tình nguyện Mùa hè xanh 2021"),
                Interest(name="Đảng viên", cv_quote="Là đảng viên từ 2019"),
                Interest(name="Sinh hoạt tôn giáo", cv_quote="sinh hoạt tại nhà thờ Tân Định mỗi Chủ nhật"),
                Interest(name="Bơi lội", cv_quote="Sở thích: bơi lội"),  # không có trong CV
            ]
        )
    )
    profile = await extract_profile(llm, cv)
    assert [entry.name for entry in profile.interests] == ["Cầu lông", "Tình nguyện"]
