"""Bộ riêng của khoa CỘNG THÊM vào bộ chung, không thay nó — kiểm trên SQL thật.

Đặt P145_TEST_DATABASE_URL trỏ vào một database đã `alembic upgrade head`. Mọi dòng tạo ở đây
mang tag riêng của lần chạy và được xoá sau khi xong.
"""

import asyncio
import os
import random
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.repositories.employees import matching_requirements


def _session_factory():
    url = os.getenv("P145_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Opt in with P145_TEST_DATABASE_URL; real PostgreSQL required")
    engine = create_async_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def test_department_set_adds_to_the_common_floor_and_wins_duplicates():
    tag = uuid4().hex[:8]
    mine, theirs = f"Khoa Nội {tag}", f"Khoa Ngoại {tag}"
    # Bộ chung (mọi cột NULL) bị ràng buộc unique theo version, nên lấy version không ai dùng.
    version = random.randint(10**6, 10**9)
    sets = {
        "common": (None, version, True),
        "mine": (mine, 1, True),
        "mine_old": (mine, 2, False),
        "theirs": (theirs, 1, True),
    }
    items = [
        ("mine", "dup", "Đọc nội quy", 1),
        ("mine", "khoa", "Việc của khoa", 2),
        ("common", "noi-quy", "đọc nội quy", 1),  # cùng việc, khác key: bộ khoa giữ bản của nó
        ("common", "chung", "Việc chung", 2),
        ("mine_old", "cu", "Bản đã ngừng áp dụng", 1),
        ("theirs", "khac", "Việc khoa khác", 1),
    ]
    ids = {name: uuid4() for name in sets}

    async def scenario():
        engine, factory = _session_factory()
        try:
            async with factory() as session:
                for name, (department, set_version, active) in sets.items():
                    await session.execute(text("""
                        INSERT INTO requirement_sets (id, name, department, version, is_active)
                        VALUES (:id, :name, :department, :version, :active)
                    """), {"id": ids[name], "name": f"{name} {tag}", "department": department,
                           "version": set_version, "active": active})
                for name, key, title, order in items:
                    await session.execute(text("""
                        INSERT INTO requirement_items (set_id, key, title, phase, offset_days, sort_order)
                        VALUES (:set_id, :key, :title, 'week1', 7, :order)
                    """), {"set_id": ids[name], "key": f"{key}-{tag}", "title": f"{title} {tag}",
                           "order": order})
                await session.commit()

                found = await matching_requirements(
                    session, ids["mine"], position="Điều dưỡng", department=mine, contract_type="probation",
                )
                return [item["key"] for item in found if item["key"].endswith(tag)]
        finally:
            async with factory() as session:
                await session.execute(text("DELETE FROM requirement_sets WHERE id = ANY(:ids)"),
                                      {"ids": list(ids.values())})
                await session.commit()
            await engine.dispose()

    assert asyncio.run(scenario()) == [f"dup-{tag}", f"khoa-{tag}", f"chung-{tag}"]
