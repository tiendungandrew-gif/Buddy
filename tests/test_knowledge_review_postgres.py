"""Xem trước tài liệu, so bản mới với bản cũ, và gợi ý số phiên bản kế tiếp.

Bốn thứ chỉ đúng hoặc sai ở tầng SQL, không test được bằng session giả:
  - toàn văn dựng lại từ `doc_chunks` phải theo đúng `ord`, không theo thứ tự DB trả về;
  - "bản trước" của bản `staging` là bản `active` cùng danh tính (bản mà publish sẽ thay),
    còn của bản đã phát hành là bản trỏ `superseded_by` vào nó — hai truy vấn khác nhau;
  - danh tính là năm cột `publish_changeset` dùng: hai tài liệu cùng tên khác `scope` là HAI
    tài liệu, không phải hai phiên bản của một tài liệu;
  - tài liệu của tổ chức khác không đọc được qua đường này.

Đặt P145_TEST_DATABASE_URL trỏ vào một database đã `alembic upgrade head`. Mọi dòng tạo ở đây
mang id riêng của lần chạy và được xoá sau khi xong.
"""

import asyncio
import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.config import get_settings
from backend.repositories.knowledge import (
    get_document_text,
    get_previous_version,
    latest_version_of,
)
from backend.services.knowledge.review import diff_documents, next_version


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


class Scenario:
    """Một tài liệu ba trạng thái: bản cũ đã bị thay, bản đang dùng, bản chờ phát hành.

    Thêm một tài liệu cùng tên nhưng khác `scope` — nó KHÔNG được tính là phiên bản của tài liệu
    trên, và một tài liệu của tổ chức khác để kiểm biên giới đọc.
    """

    TITLE = "Quy trình rửa tay"

    def __init__(self) -> None:
        self.old, self.active, self.staging = uuid4(), uuid4(), uuid4()
        self.other_scope, self.other_org = uuid4(), uuid4()
        self.changeset, self.staff, self.user = uuid4(), uuid4(), uuid4()
        self.topic = f"test-rua-tay-{uuid4().hex[:8]}"
        self.organization = get_settings().operational_organization

    async def _document(self, session, doc_id, *, status, version, effective, chunks,
                        scope="{}", organization=None, superseded_by=None, changeset=None):
        await session.execute(
            text("""
                INSERT INTO documents (id, changeset_id, title, topic_key, source_organization,
                                       scope, version, status, effective_from, superseded_by)
                VALUES (:id, :changeset, :title, :topic, :organization, CAST(:scope AS jsonb),
                        :version, :status, CAST(:effective AS date), :superseded_by)
            """),
            {"id": doc_id, "changeset": changeset, "title": self.TITLE, "topic": self.topic,
             "organization": organization or self.organization, "scope": scope, "version": version,
             "status": status, "effective": effective, "superseded_by": superseded_by},
        )
        for ord_, content in chunks:
            await session.execute(
                text("""
                    INSERT INTO doc_chunks (document_id, ord, content, embedding, embedding_model)
                    VALUES (:doc, :ord, :content, CAST(:embedding AS vector), 'test-model')
                """),
                {"doc": doc_id, "ord": ord_, "content": content,
                 "embedding": "[" + ",".join(["0.01"] * 1536) + "]"},
            )

    async def seed(self, session) -> None:
        await session.execute(
            text("INSERT INTO topics (key, name, volatility) VALUES (:k, 'Rửa tay thử', 'low')"),
            {"k": self.topic},
        )
        # `changesets.created_by` là NOT NULL và trỏ vào `users`, nên đợt cập nhật cần một người.
        await session.execute(
            text("INSERT INTO staff (id, full_name, email) VALUES (:id, 'HR Thử', :email)"),
            {"id": self.staff, "email": f"hr-{self.staff.hex[:8]}@bx.example"},
        )
        await session.execute(
            text("INSERT INTO users (id, staff_id, email, password_hash, role) "
                 "VALUES (:id, :staff, :email, 'x', 'hr')"),
            {"id": self.user, "staff": self.staff, "email": f"hr-{self.staff.hex[:8]}@bx.example"},
        )
        await session.execute(
            text("INSERT INTO changesets (id, title, status, created_by) "
                 "VALUES (:id, 'Đợt thử', 'draft', :actor)"),
            {"id": self.changeset, "actor": self.user},
        )
        # Chèn đoạn 2 TRƯỚC đoạn 1: nếu truy vấn không ORDER BY ord thì nó sẽ lộ ra ở đây.
        await self._document(session, self.old, status="superseded", version="v1.0",
                             effective="2026-01-01",
                             chunks=[(2, "Điều 2. Dùng dung dịch sát khuẩn."),
                                     (1, "Điều 1. Rửa tay bốn bước.")])
        await self._document(session, self.active, status="active", version="v1.1",
                             effective="2026-06-01",
                             chunks=[(1, "Điều 1. Rửa tay sáu bước."),
                                     (2, "Điều 2. Dùng dung dịch sát khuẩn.")])
        # `superseded_by` đặt sau: khoá ngoại đòi bản thay thế phải tồn tại trước.
        await session.execute(
            text("UPDATE documents SET superseded_by = :newer WHERE id = :older"),
            {"newer": self.active, "older": self.old},
        )
        await self._document(session, self.staging, status="staging", version="v2.0",
                             effective="2026-10-01", changeset=self.changeset,
                             chunks=[(1, "Điều 1. Rửa tay sáu bước."),
                                     (2, "Điều 2. Dùng dung dịch sát khuẩn có cồn.")])
        # Cùng tên, khác phạm vi: HAI tài liệu, không phải hai phiên bản.
        await self._document(session, self.other_scope, status="active", version="v9.9",
                             effective="2026-09-01", scope=json.dumps({"department": ["Khoa Nhi"]}),
                             chunks=[(1, "Bản riêng của Khoa Nhi.")])
        await self._document(session, self.other_org, status="active", version="v1.0",
                             effective="2026-09-01", organization="TO-CHUC-KHAC",
                             chunks=[(1, "Tài liệu của tổ chức khác.")])
        await session.commit()

    async def cleanup(self, session) -> None:
        ids = [self.old, self.active, self.staging, self.other_scope, self.other_org]
        await session.execute(text("UPDATE documents SET superseded_by = NULL WHERE id = ANY(:ids)"), {"ids": ids})
        await session.execute(text("DELETE FROM doc_chunks WHERE document_id = ANY(:ids)"), {"ids": ids})
        await session.execute(text("DELETE FROM documents WHERE id = ANY(:ids)"), {"ids": ids})
        await session.execute(text("DELETE FROM changesets WHERE id = :id"), {"id": self.changeset})
        await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": self.user})
        await session.execute(text("DELETE FROM staff WHERE id = :id"), {"id": self.staff})
        await session.execute(text("DELETE FROM topics WHERE key = :k"), {"k": self.topic})
        await session.commit()


def _run(body) -> None:
    engine, factory = _session_factory()
    scenario = Scenario()

    async def main():
        async with factory() as session:
            await scenario.seed(session)
        try:
            async with factory() as session:
                await body(session, scenario)
        finally:
            async with factory() as session:
                await scenario.cleanup(session)
            await engine.dispose()

    asyncio.run(main())


def test_full_text_follows_chunk_order_not_insert_order():
    async def body(session, scenario: Scenario):
        document = await get_document_text(session, scenario.old)
        assert document is not None and document["chunks"] == 2
        # Đoạn 2 được chèn trước đoạn 1 lúc seed; toàn văn vẫn phải ra theo `ord`.
        assert document["content"].index("Điều 1.") < document["content"].index("Điều 2.")
        assert document["version"] == "v1.0" and document["status"] == "superseded"
        assert document["has_upload"] is False  # không có tệp gốc, nhưng toàn văn vẫn đọc được

    _run(body)


def test_other_organizations_document_is_not_readable():
    async def body(session, scenario: Scenario):
        assert await get_document_text(session, scenario.other_org) is None

    _run(body)


def test_staging_compares_against_the_active_version_it_will_replace():
    async def body(session, scenario: Scenario):
        previous = await get_previous_version(session, scenario.staging)
        assert previous is not None
        assert previous["document_id"] == str(scenario.active), "bản staging so với bản đang dùng"
        assert previous["version"] == "v1.1"

        current = await get_document_text(session, scenario.staging)
        result = diff_documents(previous["content"], current["content"])
        assert not result["identical"]
        assert result["added"] == 1 and result["removed"] == 1
        assert any("có cồn" in row for row in result["lines"] if row.startswith("+"))

    _run(body)


def test_published_version_compares_against_the_one_it_superseded():
    async def body(session, scenario: Scenario):
        previous = await get_previous_version(session, scenario.active)
        assert previous is not None
        assert previous["document_id"] == str(scenario.old), "bản đang dùng so với bản nó đã thay"
        assert previous["version"] == "v1.0"

    _run(body)


def test_a_first_version_has_nothing_to_compare():
    async def body(session, scenario: Scenario):
        # Tài liệu cùng tên nhưng khác phạm vi: không phải phiên bản của tài liệu kia.
        assert await get_previous_version(session, scenario.other_scope) is None

    _run(body)


def test_next_version_matches_on_identity_including_scope():
    async def body(session, scenario: Scenario):
        latest = await latest_version_of(
            session, title=Scenario.TITLE, topic_key=scenario.topic, scope=None
        )
        assert latest is not None
        # Mới nhất theo `effective_from`, nên bản staging 2026-10-01 thắng bản active 2026-06-01.
        assert latest["version"] == "v2.0" and latest["version_count"] == 3
        assert next_version(latest["version"]) == "v2.1"

        # Phạm vi khác → tài liệu khác → chuỗi phiên bản riêng, không thấy v2.0.
        scoped = await latest_version_of(
            session, title=Scenario.TITLE, topic_key=scenario.topic,
            scope={"department": ["Khoa Nhi"]},
        )
        assert scoped is not None and scoped["version"] == "v9.9" and scoped["version_count"] == 1
        assert next_version(scoped["version"]) == "v9.10"

        # Tên khác → chưa có bản nào.
        assert await latest_version_of(
            session, title="Tài liệu chưa từng có", topic_key=scenario.topic, scope=None
        ) is None

    _run(body)
