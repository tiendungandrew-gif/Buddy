import asyncio
import json

import pytest

from backend.services.plans import sets as requirement_sets
from backend.services.plans.extract import Document, ExtractedRequirement, ExtractedSet
from backend.services.plans.sets import extract_common, select_common_documents, select_role_documents


class SourceModel:
    def __init__(self):
        self.calls = 0
        self.scopes = []
        self.prompts = []

    async def ainvoke(self, messages):
        self.calls += 1
        payload = json.loads(messages[1]["content"].split("DỮ LIỆU (JSON):\n", 1)[1])
        self.scopes.append(payload["vi_tri"])
        self.prompts.append(messages[0]["content"])
        sources = payload["tai_lieu"]
        return ExtractedSet(items=[
            ExtractedRequirement(
                key="hoan-thanh-dao-tao", title="Hoàn thành đào tạo hội nhập",
                offset_days=7, source_document_id=source["document_id"],
                source_quote="Phải hoàn thành đào tạo hội nhập trong tuần đầu tiên."
            )
            for source in sources if "Phải hoàn thành đào tạo hội nhập trong tuần đầu tiên." in source["text"]
        ])


@pytest.mark.asyncio
@pytest.mark.parametrize("position,department", [(None, None), ("Điều dưỡng", "Khoa nội")])
async def test_propose_accepts_published_documents_with_new_topic(monkeypatch, position, department):
    async def sources(session, **filters):
        topic = "hoi-nhap-nhan-vien-moi"
        if filters.get("topic_keys") and topic not in filters["topic_keys"]:
            return []
        assert filters["statuses"] == ("active",)
        return [{"document_id": "new-source", "title": "Sổ tay nhân viên mới",
                 "content": "Phải hoàn thành đào tạo hội nhập trong tuần đầu tiên.",
                 "topic_key": topic}]

    monkeypatch.setattr(requirement_sets.knowledge_repo, "list_active_documents", sources)
    monkeypatch.setattr(requirement_sets, "get_llm", lambda tier: SourceModel())
    monkeypatch.setattr(requirement_sets, "structured_output", lambda model, schema: model)
    result = await requirement_sets.propose(
        None, name="New knowledge", position=position, department=department, contract_type=None,
    )
    assert result["documents"][0]["id"] == "new-source"
    assert len(result["items"]) == 1


@pytest.mark.asyncio
async def test_common_refresh_accepts_new_topic(monkeypatch):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def session():
        yield None

    async def sources(session, **filters):
        topic = "hoi-nhap-nhan-vien-moi"
        if filters.get("topic_keys") and topic not in filters["topic_keys"]:
            return []
        return [{"document_id": "new-source", "title": "Sổ tay nhân viên mới",
                 "content": "Thông tin tham khảo.", "topic_key": topic}]

    monkeypatch.setattr(requirement_sets, "Session", session)
    monkeypatch.setattr(requirement_sets.knowledge_repo, "list_active_documents", sources)
    monkeypatch.setattr(requirement_sets, "get_llm", lambda tier: SourceModel())
    monkeypatch.setattr(requirement_sets, "structured_output", lambda model, schema: model)
    result = await requirement_sets.refresh_common()
    assert result["status"] == "empty"
    assert result["documents"] == 1


@pytest.mark.asyncio
async def test_auto_extract_batches_and_deduplicates_cited_requirements():
    sentence = "Phải hoàn thành đào tạo hội nhập trong tuần đầu tiên."
    documents = [
        Document("a", "Sổ tay", "x" * 20_100 + sentence),
        Document("b", "Quy trình", sentence),
    ]
    model = SourceModel()

    result = await extract_common(documents, model)

    assert model.calls >= 2
    assert len(result.accepted) == 1
    assert result.accepted[0]["source_quote"] == sentence
    assert any(row["reason"] == "duplicate_key" for row in result.rejected)


@pytest.mark.asyncio
async def test_role_extract_batches_large_documents_with_position_in_every_request():
    sentence = "Phải hoàn thành đào tạo hội nhập trong tuần đầu tiên."
    model = SourceModel()
    result = await extract_common(
        [Document("a", "Danh mục theo vai trò", "x" * 20_100 + sentence)], model,
        prompt="Trích cho đúng vị trí", scope={"vi_tri": "Bác sĩ", "phong_ban": None, "loai_hd": None},
    )
    assert len(result.accepted) == 1
    assert model.calls >= 2
    assert model.scopes == ["Bác sĩ"] * model.calls
    assert model.prompts == ["Trích cho đúng vị trí"] * model.calls


@pytest.mark.asyncio
async def test_batches_run_two_at_a_time_and_keep_source_order():
    class ConcurrentModel:
        active = 0
        peak = 0

        async def ainvoke(self, messages):
            payload = json.loads(messages[1]["content"].split("DỮ LIỆU (JSON):\n", 1)[1])
            source = payload["tai_lieu"][0]
            self.active += 1
            self.peak = max(self.peak, self.active)
            await asyncio.sleep(0.02 if source["document_id"] == "first" else 0.001)
            self.active -= 1
            return ExtractedSet(items=[ExtractedRequirement(
                key=part["document_id"], title=part["document_id"], offset_days=0,
                source_document_id=part["document_id"],
                source_quote=f"Ngày đầu, hoàn thành việc {part['document_id']}.",
            ) for part in payload["tai_lieu"]])

    docs = [Document(name, name, f"Ngày đầu, hoàn thành việc {name}." + "x" * 19_000)
            for name in ("first", "second", "third")]
    model = ConcurrentModel()
    result = await extract_common(docs, model)
    assert model.peak == 2
    assert [item["key"] for item in result.accepted] == ["first", "second", "third"]


def test_role_sources_prioritize_matching_title_and_bound_input():
    documents = [
        Document("unrelated", "Khoa Nội - Điều dưỡng", "x" * 60_000),
        Document("role", "Bác sĩ - Khoa ngoại", "y" * 6_000),
        Document("general", "Hội nhập chung", "z" * 10_000),
    ]
    selected = select_role_documents(documents, position="Bác sĩ", department="Khoa ngoại")
    assert [document.document_id for document in selected] == ["role", "general"]


def test_common_sources_exclude_department_and_oversized_catalog():
    documents = [
        Document("department", "Hướng dẫn Khoa Ngoại", "x" * 5_000),
        Document("catalog", "Danh mục yêu cầu bắt buộc", "x" * 83_000),
        Document("training", "Đào tạo hội nhập", "x" * 15_000),
        Document("handbook", "Sổ tay nhân viên", "x" * 10_000),
    ]
    assert [d.document_id for d in select_common_documents(documents)] == ["training", "handbook"]


def test_classify_common_documents_reports_why_each_source_was_dropped():
    from backend.services.plans.sets import classify_common_documents

    documents = [
        Document("dept", "Hướng dẫn Khoa Ngoại", "x" * 5_000),
        Document("huge", "Sổ tay nhân viên mới", "x" * 45_000),
        Document("ok", "Đào tạo hội nhập", "x" * 10_000),
    ]
    selected, excluded = classify_common_documents(documents)
    assert [d.document_id for d in selected] == ["ok"]
    assert excluded["title"] == ["Hướng dẫn Khoa Ngoại"]
    assert excluded["size"] == ["Sổ tay nhân viên mới"]
    assert excluded["budget"] == []
    # classify và select dùng chung một luật: chọn ra phải giống hệt nhau.
    assert [d.document_id for d in select_common_documents(documents)] == ["ok"]


def test_common_sources_keep_handbook_sized_documents():
    """Sổ tay/quy chế tổng hợp (~25k ký tự) là nguồn chính, không được loại vì dài."""
    documents = [Document("handbook", "Sổ tay nhân viên mới", "x" * 25_000)]
    assert [d.document_id for d in select_common_documents(documents)] == ["handbook"]


def test_owner_role_aliases_normalize_instead_of_rejecting():
    from backend.services.plans.extract import normalize_owner_role

    assert normalize_owner_role("Phòng TCCB") == "hr"
    assert normalize_owner_role("CNTT") == "it"
    assert normalize_owner_role("người hướng dẫn") == "mentor"
    assert normalize_owner_role("Trưởng khoa") == "manager"
    assert normalize_owner_role("hr") == "hr"
    # Giá trị của verify_by lọt sang và tên đơn vị lạ: không đoán, coi như không nêu.
    assert normalize_owner_role("approver") is None
    assert normalize_owner_role("system") is None
    assert normalize_owner_role("Tổ thẩm định độc lập") is None
    assert normalize_owner_role(None) is None


def test_both_deadline_fields_keep_offset_instead_of_rejecting():
    """Model hay điền cả hai trường hạn: offset có cấu trúc thắng, event dư thì bỏ."""
    from backend.services.plans.extract import ExtractedSet, validate

    item = ExtractedRequirement(
        key="gap-mentor", title="Gặp người hướng dẫn", source_document_id="d1",
        source_quote="Nhân viên gặp người hướng dẫn trong tuần đầu tiên.",
        offset_days=7, deadline_event="trong tuần đầu tiên", owner_role="Phòng TCCB",
    )
    result = validate(
        ExtractedSet(items=[item]),
        [Document("d1", "T", "Nhân viên gặp người hướng dẫn trong tuần đầu tiên.")],
    )
    assert not result.rejected
    assert [row["key"] for row in result.accepted] == ["gap-mentor"]
    assert result.accepted[0]["owner_role"] == "hr"
    assert result.accepted[0]["deadline_event"] is None


@pytest.mark.asyncio
async def test_common_job_reports_result_without_waiting_for_extraction(monkeypatch):
    class Tasks:
        def add_task(self, function, *args):
            self.function, self.args = function, args

    async def fake_refresh(*, include_staging):
        assert include_staging is True
        return {"status": "draft_saved", "items": 2, "documents": 1}

    monkeypatch.setattr(requirement_sets, "refresh_common", fake_refresh)
    tasks = Tasks()
    job_id = requirement_sets.start_common_job(tasks)
    assert requirement_sets.common_job_status(job_id) == {"status": "running"}
    await tasks.function(*tasks.args)
    assert requirement_sets.common_job_status(job_id)["status"] == "draft_saved"



def test_department_scope_must_be_copied_from_the_document():
    class ScopeModel:
        def __init__(self, department, position):
            self.found = requirement_sets.DocumentScope(department=department, position=position)

        async def ainvoke(self, messages):
            return self.found

    document = Document("d1", "v03-dieu-duong-khoa-cap-cuu",
                        "Áp dụng cho: điều dưỡng mới tại Khoa Cấp cứu, vị trí “Điều dưỡng”.", "role")

    assert asyncio.run(requirement_sets.detect_scope(document, ScopeModel("khoa cấp cứu", "Điều dưỡng"))) \
        == ("Khoa Cấp cứu", "Điều dưỡng")
    # Tên model tự đặt, không có trong tài liệu, không được thành khoá khớp nhân sự.
    assert asyncio.run(requirement_sets.detect_scope(document, ScopeModel("Khoa Hồi sức", None))) == (None, None)
