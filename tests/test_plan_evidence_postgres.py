"""Opt-in real PostgreSQL test: plan evidence reads the operational store, scoped like chat does.

The unit tests fake the retrieval, so the scope filter itself — the jsonb `scope` matching that
decides which HR document reaches the planning agent — is only ever exercised here. Fake vectors,
no embedding model, no LLM.

Set P145_TEST_DATABASE_URL to a disposable database at `alembic upgrade head`. Every row created
here carries a run-specific topic key and is removed afterwards.
"""

import asyncio
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.config import get_settings, today_local
from backend.repositories.knowledge import retrieve_top_chunks
from backend.services.knowledge.research import dimensions
from backend.services.plans import evidence as plan_evidence
from backend.services.plans.draft import Requirement

REQS = [Requirement("safety", "Hoàn thành khóa đào tạo an toàn", None, "week1", 2, "system")]
ROSTER = {"vi_tri": "Điều dưỡng", "phong_ban": "Khoa Nội", "chi_nhanh": "HCM", "loai_hd": "fulltime"}
# (name, title, scope, status, synthetic)
DOCUMENTS = (
    ("wildcard", "Quy chế chung", "{}", "active", False),
    ("noi", "Quy trình Khoa Nội", '{"department":["Khoa Nội"]}', "active", True),
    ("ngoai", "Quy trình Khoa Ngoại", '{"department":["Khoa Ngoại"]}', "active", False),
    ("staging", "Bản nháp chưa phát hành", "{}", "staging", False),
)


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _seed(session, *, topic: str, documents: dict[str, UUID], vector: str, employee=None):
    settings = get_settings()
    await session.execute(text("INSERT INTO topics (key, name) VALUES (:k, 'Test')"), {"k": topic})
    for name, title, scope, status, synthetic in DOCUMENTS:
        if name not in documents:
            continue
        await session.execute(
            text("""
                INSERT INTO documents (id,title,topic_key,source_organization,scope,version,status,
                                       effective_from,synthetic)
                VALUES (:id,:title,:topic,:org,CAST(:scope AS jsonb),'1',:status,CURRENT_DATE - 1,:synthetic)
            """),
            {"id": documents[name], "title": title, "topic": topic, "scope": scope, "status": status,
             "synthetic": synthetic, "org": settings.operational_organization},
        )
        await session.execute(
            text("""
                INSERT INTO doc_chunks (document_id,ord,heading,content,embedding,embedding_model)
                VALUES (:id,1,'1',:content,CAST(:vector AS vector),:model)
            """),
            {"id": documents[name], "content": title, "vector": vector,
             "model": settings.operational_embedding_name},
        )
    if employee:
        staff_id, employee_id = employee
        await session.execute(
            text("INSERT INTO staff (id, full_name, email) VALUES (:id, 'Test NV', :email)"),
            {"id": staff_id, "email": f"test-{staff_id.hex[:8]}@bx.example"},
        )
        await session.execute(
            text("""
                INSERT INTO employees (id,staff_id,position,department,branch,contract_type,start_date,shift,status)
                VALUES (:id,:staff,'Điều dưỡng','Khoa Nội','HCM','fulltime',CURRENT_DATE,'office','active')
            """),
            {"id": employee_id, "staff": staff_id},
        )
    await session.commit()


async def _cleanup(session, *, topic: str, documents: dict[str, UUID], employee=None):
    ids = list(documents.values())
    await session.execute(text("DELETE FROM doc_chunks WHERE document_id = ANY(:ids)"), {"ids": ids})
    await session.execute(text("DELETE FROM documents WHERE id = ANY(:ids)"), {"ids": ids})
    if employee:
        staff_id, employee_id = employee
        await session.execute(text("DELETE FROM employees WHERE id = :id"), {"id": employee_id})
        await session.execute(text("DELETE FROM staff WHERE id = :id"), {"id": staff_id})
    await session.execute(text("DELETE FROM topics WHERE key = :k"), {"k": topic})
    await session.commit()


def test_plan_evidence_sees_only_published_in_scope_documents(monkeypatch):
    monkeypatch.setattr(get_settings(), "plan_evidence_enabled", True)  # conftest turns it off
    engine, factory = _session_factory()
    dims = dimensions(get_settings().operational_embedding_name)
    vector = "[" + ",".join(["0.01"] * dims) + "]"
    topic = f"test-topic-{uuid4().hex[:8]}"
    documents = {name: uuid4() for name, *_ in DOCUMENTS}

    async def fake_embed(queries):
        return [[0.01] * dims for _ in queries]

    async def scenario():
        async with factory() as session:
            await _seed(session, topic=topic, documents=documents, vector=vector)
        try:
            async with factory() as session:
                evidence = await plan_evidence.gather(session, ROSTER, REQS, embed_fn=fake_embed)
            # So theo id của chính test: kho dùng chung có thể đã có tài liệu khác khớp wildcard.
            got = {e.citation["document_id"] for e in evidence}
            # Wildcard áp dụng cho mọi người; Khoa Nội đúng phạm vi; Khoa Ngoại và bản nháp thì không.
            assert str(documents["wildcard"]) in got and str(documents["noi"]) in got
            assert str(documents["ngoai"]) not in got and str(documents["staging"]) not in got
            noi = next(e for e in evidence if e.citation["document_id"] == str(documents["noi"]))
            assert noi.citation["document_id"] == str(documents["noi"])
            assert noi.citation["synthetic"] is True  # the HR flag survives into the citation
            assert noi.citation["section"] == "1" and noi.citation["version"] == "1"

            async with factory() as session:
                other = await plan_evidence.gather(
                    session, ROSTER | {"phong_ban": "Khoa Ngoại"}, REQS, embed_fn=fake_embed
                )
            other_ids = {e.citation["document_id"] for e in other}
            assert str(documents["ngoai"]) in other_ids and str(documents["noi"]) not in other_ids
        finally:
            async with factory() as session:
                await _cleanup(session, topic=topic, documents=documents)
            await engine.dispose()

    asyncio.run(scenario())


def test_chat_retrieval_scopes_by_the_employee_record():
    """The same SQL serves chat; its scope comes from the employee row instead of the roster."""
    engine, factory = _session_factory()
    dims = dimensions(get_settings().operational_embedding_name)
    vector = "[" + ",".join(["0.01"] * dims) + "]"
    topic = f"test-topic-{uuid4().hex[:8]}"
    documents = {name: uuid4() for name in ("wildcard", "noi", "ngoai")}
    employee = (uuid4(), uuid4())

    async def scenario():
        async with factory() as session:
            await _seed(session, topic=topic, documents=documents, vector=vector, employee=employee)
        try:
            async with factory() as session:
                rows = await retrieve_top_chunks(session, employee[1], [0.01] * dims)
                seen = {str(r["document_id"]) for r in rows}
                assert str(documents["wildcard"]) in seen and str(documents["noi"]) in seen
                assert str(documents["ngoai"]) not in seen
                assert await retrieve_top_chunks(session, uuid4(), [0.01] * dims) == []
        finally:
            async with factory() as session:
                await _cleanup(session, topic=topic, documents=documents, employee=employee)
            await engine.dispose()

    asyncio.run(scenario())


def test_document_effective_today_is_visible_even_when_postgres_runs_utc(monkeypatch):
    """HR chọn ngày hiệu lực trên lịch của họ; Postgres chạy UTC thì lệch một ngày.

    Tài liệu phát hành từ 00:00 đến 07:00 giờ Việt Nam có effective_from = hôm nay theo lịch VN,
    nhưng CURRENT_DATE của Postgres còn là hôm qua — tài liệu hiện "Đang sử dụng" mà agent không
    thấy, im lặng, tới tận trưa. Test này chốt rằng bộ lọc so với ngày của TỔ CHỨC.
    """
    monkeypatch.setattr(get_settings(), "plan_evidence_enabled", True)
    engine, factory = _session_factory()
    dims = dimensions(get_settings().operational_embedding_name)
    vector = "[" + ",".join(["0.01"] * dims) + "]"
    topic = f"test-topic-{uuid4().hex[:8]}"
    documents = {"wildcard": uuid4()}

    async def fake_embed(queries):
        return [[0.01] * dims for _ in queries]

    async def scenario():
        async with factory() as session:
            await _seed(session, topic=topic, documents=documents, vector=vector)
            # Ngày hiệu lực = hôm nay theo lịch tổ chức, có thể đi trước CURRENT_DATE của Postgres.
            await session.execute(
                text("UPDATE documents SET effective_from = :today WHERE id = :id"),
                {"today": today_local(), "id": documents["wildcard"]},
            )
            await session.commit()
        try:
            async with factory() as session:
                evidence = await plan_evidence.gather(session, ROSTER, REQS, embed_fn=fake_embed)
            assert str(documents["wildcard"]) in {e.citation["document_id"] for e in evidence}
        finally:
            async with factory() as session:
                await _cleanup(session, topic=topic, documents=documents)
            await engine.dispose()

    asyncio.run(scenario())
