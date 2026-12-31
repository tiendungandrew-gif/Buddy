"""Opt-in real PostgreSQL test for the seam the knowledge-base ingest flow writes into.

`scripts/extract_requirements.py --source db` reads mandatory requirements out of
`documents`/`doc_chunks`. This pins what that reader expects, so the ingest flow being built
separately has something to check itself against. Fake vectors, no embedding or LLM calls.

Set P145_TEST_DATABASE_URL to a disposable database at `alembic upgrade head`. Every row created
here carries a run-specific topic key and is removed afterwards.
"""

import asyncio
import os
from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.config import get_settings
from backend.exceptions import ConflictError, InvalidInputError
from backend.repositories.knowledge import list_active_documents
from backend.services.knowledge.ingest import resolve_topic
from backend.services.plans import sets as requirement_sets

ZERO_VECTOR = "[" + ",".join(["0"] * 1536) + "]"


def test_extract_source_db_sees_only_published_in_scope_documents():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    topic = f"test-topic-{uuid4().hex[:8]}"
    other_topic = f"test-other-{uuid4().hex[:8]}"
    documents = {name: uuid4() for name in ("wildcard", "noi", "staging", "expired", "future", "other_topic")}

    async def scenario():
        async with session_factory() as session:
            await session.execute(
                text("INSERT INTO topics (key, name) VALUES (:a, 'Test'), (:b, 'Test khác')"),
                {"a": topic, "b": other_topic},
            )
            rows = [
                ("wildcard", "Nội quy chung", topic, "{}", "active", "2026-01-01", None),
                ("noi", "Quy trình Khoa Nội", topic, '{"department":["Khoa Nội"]}', "active", "2026-01-01", None),
                ("staging", "Bản nháp", topic, "{}", "staging", "2026-01-01", None),
                ("expired", "Bản cũ", topic, "{}", "active", "2026-01-01", "2026-06-30"),
                ("future", "Bản tương lai", topic, "{}", "active", "2026-12-01", None),
                ("other_topic", "Chủ đề khác", other_topic, "{}", "active", "2026-01-01", None),
            ]
            for name, title, topic_key, scope, status, start, end in rows:
                await session.execute(
                    text(
                        """
                        INSERT INTO documents (id,title,topic_key,scope,version,status,effective_from,effective_to)
                        VALUES (:id,:title,:topic,CAST(:scope AS jsonb),'1',:status,CAST(:start AS date),
                                CAST(:end AS date))
                        """
                    ),
                    {
                        "id": documents[name],
                        "title": title,
                        "topic": topic_key,
                        "scope": scope,
                        "status": status,
                        "start": start,
                        "end": end,
                    },
                )
            # Two chunks on the wildcard document: the reader must rebuild them in `ord` order.
            for name, ord_, content in [
                ("wildcard", 2, "Câu thứ hai."),
                ("wildcard", 1, "Câu thứ nhất."),
                ("noi", 1, "Điều dưỡng Khoa Nội dự buổi giới thiệu khoa."),
                ("staging", 1, "Chưa duyệt."),
                ("expired", 1, "Hết hiệu lực."),
                ("future", 1, "Chưa tới hiệu lực."),
                ("other_topic", 1, "Chủ đề khác."),
            ]:
                await session.execute(
                    text(
                        "INSERT INTO doc_chunks (document_id,ord,content,embedding)"
                        " VALUES (:id,:ord,:content,CAST(:v AS vector))"
                    ),
                    {"id": documents[name], "ord": ord_, "content": content, "v": ZERO_VECTOR},
                )
            # Tệp tải lên có Markdown trung gian: toàn văn dựng từ nó (giữ tiêu đề mục, nối dòng PDF), không ghép chunk.
            await session.execute(
                text(
                    "INSERT INTO knowledge_uploads (document_id,filename,content_type,sha256,body,markdown)"
                    " VALUES (:id,'noi.pdf','application/pdf','x',:body,:markdown)"
                ),
                {"id": documents["noi"], "body": b"%PDF", "markdown": (
                    "<!-- source: noi.pdf | page 1/1 | method: parser -->\n\n"
                    "# Giới thiệu\n\nĐiều dưỡng Khoa Nội\ndự buổi giới thiệu khoa."
                )},
            )
            await session.commit()

            def titles(rows):
                return {row["title"] for row in rows if row["topic_key"] in {topic, other_topic}}

            in_noi = await list_active_documents(
                session, topic_keys=[topic], scope={"department": ["Khoa Nội"]}, as_of="2026-10-01"
            )
            # staging, expired, future and the other topic are all out; scope-less documents apply to everyone.
            assert titles(in_noi) == {"Nội quy chung", "Quy trình Khoa Nội"}

            in_admin = await list_active_documents(
                session, topic_keys=[topic], scope={"department": ["Hành chính"]}, as_of="2026-10-01"
            )
            assert titles(in_admin) == {"Nội quy chung"}

            no_scope = await list_active_documents(session, topic_keys=[topic], scope={}, as_of="2026-10-01")
            assert titles(no_scope) == {"Nội quy chung"}

            both_topics = await list_active_documents(session, topic_keys=None, scope={}, as_of="2026-10-01")
            assert titles(both_topics) == {"Nội quy chung", "Chủ đề khác"}

            rebuilt = next(row for row in in_noi if row["title"] == "Nội quy chung")
            assert rebuilt["content"] == "Câu thứ nhất.\nCâu thứ hai."
            from_markdown = next(row for row in in_noi if row["title"] == "Quy trình Khoa Nội")
            assert from_markdown["content"] == "# Giới thiệu\n\nĐiều dưỡng Khoa Nội dự buổi giới thiệu khoa."

            # A date before the future document takes effect still excludes it; after, it appears.
            later = await list_active_documents(session, topic_keys=[topic], scope={}, as_of="2026-12-02")
            assert "Bản tương lai" in titles(later)

    async def run():
        try:
            await scenario()
        finally:
            async with session_factory() as session:
                await session.execute(
                    text("DELETE FROM documents WHERE topic_key = ANY(:keys)"), {"keys": [topic, other_topic]}
                )
                await session.execute(text("DELETE FROM topics WHERE key = ANY(:keys)"), {"keys": [topic, other_topic]})
                await session.commit()
            await engine.dispose()

    asyncio.run(run())


def test_resolve_topic_matches_without_diacritics_before_creating():
    """HR gõ chủ đề bằng tay, nên 'dao tao bat buoc' phải trúng 'Đào tạo bắt buộc' đã có.

    Không khớp được là đẻ chủ đề trùng, và chủ đề trùng nghĩa là tài liệu cùng một việc nằm
    hai nơi — truy xuất theo chủ đề và định tuyến câu hỏi cho người phụ trách đều lệch theo.
    """
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid4().hex[:8]
    existing = f"dao-tao-{suffix}"
    actor = uuid4()

    async def scenario():
        async with session_factory() as session:
            await session.execute(
                text("INSERT INTO topics (key, name) VALUES (:key, :name)"),
                {"key": existing, "name": f"Đào tạo bắt buộc {suffix}"},
            )
            await session.commit()
        try:
            async with session_factory() as session:
                # Cùng chữ, khác dấu và khác hoa thường: đều phải về đúng chủ đề đã có.
                for typed in (
                    f"Đào tạo bắt buộc {suffix}",
                    f"dao tao bat buoc {suffix}",
                    f"DAO TAO BAT BUOC {suffix}",
                    existing,
                ):
                    assert await resolve_topic(session, typed, actor_user_id=actor) == existing

                # Chữ khác hẳn thì lập chủ đề mới, key là slug của chữ HR gõ.
                fresh = await resolve_topic(session, f"Nội quy lao động {suffix}", actor_user_id=actor)
                assert fresh == f"noi-quy-lao-dong-{suffix}"

                for blank in ("", "   ", "!!!"):
                    with pytest.raises(InvalidInputError):
                        await resolve_topic(session, blank, actor_user_id=actor)
                await session.rollback()  # chủ đề mới chỉ sống trong test này
        finally:
            async with session_factory() as session:
                await session.execute(text("DELETE FROM topics WHERE key = :key"), {"key": existing})
                await session.commit()
            await engine.dispose()

    asyncio.run(scenario())


def test_approve_rejects_a_requirement_whose_quote_is_not_in_the_document():
    """Cửa kiểm phải chạy LẠI lúc nạp, không chỉ lúc rút trích.

    Giữa hai bước, đề xuất nằm ở trình duyệt — tức là dữ liệu sửa được. Nếu `approve` tin nó,
    bất kỳ ai gọi được API đều ghi thẳng vào bộ yêu cầu một nghĩa vụ mà tài liệu không hề nói,
    mà bộ yêu cầu chính là cái sàn dùng để chấm agent sinh lộ trình.
    """
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    topic = f"test-topic-{uuid4().hex[:8]}"
    document_id = uuid4()
    that_sentence = "Nhân viên mới phải hoàn thành khóa đào tạo an toàn người bệnh trong tuần đầu tiên."

    def requirement(quote: str) -> dict:
        return {
            "key": "safety", "title": "Hoàn thành đào tạo an toàn", "description": None,
            "phase": "week1", "offset_days": 7, "verify_by": "system", "owner_role": None,
            "accepts_prior_cert": False, "topic_key": topic, "weight": 1, "sort_order": 0,
            "source_document_id": str(document_id), "source_document_title": "Quy định đào tạo",
            "source_quote": quote,
        }

    async def scenario():
        settings = get_settings()
        async with session_factory() as session:
            await session.execute(text("INSERT INTO topics (key, name) VALUES (:k, 'Test')"), {"k": topic})
            await session.execute(
                text("""
                    INSERT INTO documents (id,title,topic_key,source_organization,version,status,effective_from)
                    VALUES (:id,'Quy định đào tạo',:topic,:org,'1','active',CURRENT_DATE - 1)
                """),
                {"id": document_id, "topic": topic, "org": settings.operational_organization},
            )
            await session.execute(
                text("""
                    INSERT INTO doc_chunks (document_id,ord,heading,content,embedding,embedding_model)
                    VALUES (:id,0,'1',:content,CAST(:v AS vector),'test-model')
                """),
                {"id": document_id, "content": that_sentence, "v": ZERO_VECTOR},
            )
            await session.commit()
        try:
            async with session_factory() as session:
                scope = dict(name=f"Test {topic}", position=f"Test {topic}", department=None, contract_type=None,
                             as_of=date.today(), reviewer="test@example.com")
                # Câu trích bịa: tài liệu không có câu này.
                with pytest.raises(InvalidInputError, match="không kiểm lại được"):
                    await requirement_sets.approve(
                        session, items=[requirement("Nhân viên phải nộp 50 triệu tiền ký quỹ.")], **scope
                    )
                async with session_factory() as check:
                    assert (await check.execute(
                        text("SELECT count(*) FROM requirement_sets WHERE name = :n"), {"n": scope["name"]}
                    )).scalar_one() == 0

                # Câu trích có thật: nạp được, và bộ mới là bản đang hoạt động.
                loaded = await requirement_sets.approve(session, items=[requirement(that_sentence)], **scope)
                assert loaded["items"] == 1 and loaded["version"] >= 1

                set_id = loaded["set_id"]
                off = await requirement_sets.set_active(
                    session, set_id=UUID(set_id), active=False, reviewer=scope["reviewer"]
                )
                assert off["is_active"] is False
                on = await requirement_sets.set_active(
                    session, set_id=UUID(set_id), active=True, reviewer=scope["reviewer"]
                )
                assert on["is_active"] is True

                await session.execute(text("UPDATE documents SET status = 'staging' WHERE id = :id"),
                                      {"id": document_id})
                await session.commit()
                await requirement_sets.set_active(
                    session, set_id=UUID(set_id), active=False, reviewer=scope["reviewer"]
                )
                staging_on = await requirement_sets.set_active(
                    session, set_id=UUID(set_id), active=True, reviewer=scope["reviewer"]
                )
                assert staging_on["is_active"] is True
                await requirement_sets.set_active(
                    session, set_id=UUID(set_id), active=False, reviewer=scope["reviewer"]
                )
                await session.execute(text("UPDATE requirement_items SET source_quote = 'Câu không có thật' WHERE set_id = :id"),
                                      {"id": UUID(set_id)})
                await session.commit()
                with pytest.raises(ConflictError, match="Chưa thể áp dụng"):
                    await requirement_sets.set_active(
                        session, set_id=UUID(set_id), active=True, reviewer=scope["reviewer"]
                    )
                assert (await session.execute(
                    text("SELECT is_active FROM requirement_sets WHERE id = :id"), {"id": UUID(set_id)}
                )).scalar_one() is False
        finally:
            async with session_factory() as session:
                await session.execute(text("""
                    DELETE FROM requirement_items WHERE set_id IN
                        (SELECT id FROM requirement_sets WHERE name LIKE :n)"""), {"n": f"Test {topic}%"})
                await session.execute(text("DELETE FROM requirement_sets WHERE name LIKE :n"),
                                      {"n": f"Test {topic}%"})
                await session.execute(text("DELETE FROM doc_chunks WHERE document_id = :id"), {"id": document_id})
                await session.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document_id})
                await session.execute(text("DELETE FROM topics WHERE key = :k"), {"k": topic})
                await session.commit()
            await engine.dispose()

    asyncio.run(scenario())
