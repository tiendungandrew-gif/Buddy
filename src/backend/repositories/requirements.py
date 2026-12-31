"""Writing a reviewed requirement set. Every SQL statement about requirement sets lives here."""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ITEM_COLUMNS = (
    "key",
    "title",
    "description",
    "phase",
    "offset_days",
    "deadline_event",
    "verify_by",
    "weight",
    "owner_role",
    "accepts_prior_cert",
    "topic_key",
    "sort_order",
    "source_document_id",
    "source_document_title",
    "source_quote",
)


async def list_sets(session: AsyncSession) -> list[dict[str, Any]]:
    result = await session.execute(text("""
        SELECT s.id::text AS id, s.name, s.position, s.department, s.contract_type,
               s.version, s.is_active, s.created_at,
               COALESCE(jsonb_agg(jsonb_build_object(
                   'key', i.key, 'title', i.title, 'phase', i.phase,
                   'offset_days', i.offset_days, 'deadline_event', i.deadline_event,
                   'source_document_title', i.source_document_title,
                   'source_document_status', d.status
               ) ORDER BY i.sort_order, i.key) FILTER (WHERE i.id IS NOT NULL), '[]'::jsonb) AS items
        FROM requirement_sets s
        LEFT JOIN requirement_items i ON i.set_id = s.id
        LEFT JOIN documents d ON d.id::text = i.source_document_id
        GROUP BY s.id
        ORDER BY s.is_active DESC, s.created_at DESC, s.version DESC
    """))
    return [dict(row) for row in result.mappings().all()]



async def get_set_for_update(session: AsyncSession, set_id: UUID) -> dict[str, Any] | None:
    result = await session.execute(text("""
        SELECT id, name, position, department, contract_type, is_active
        FROM requirement_sets WHERE id = :id FOR UPDATE
    """), {"id": set_id})
    row = result.mappings().one_or_none()
    return dict(row) if row else None


async def update_active(session: AsyncSession, set_id: UUID, active: bool) -> None:
    await session.execute(
        text("UPDATE requirement_sets SET is_active = :active WHERE id = :id"),
        {"id": set_id, "active": active},
    )


async def next_version(session: AsyncSession, *, position: str | None, department: str | None, contract_type: str | None) -> int:
    """Sets are versioned, never edited in place: a plan already made keeps the set it was made from."""
    result = await session.execute(
        text(
            """
            SELECT COALESCE(MAX(version), 0) + 1 FROM requirement_sets
            WHERE position IS NOT DISTINCT FROM :position
              AND department IS NOT DISTINCT FROM :department
              AND contract_type IS NOT DISTINCT FROM :contract_type
            """
        ),
        {"position": position, "department": department, "contract_type": contract_type},
    )
    return int(result.scalar_one())


async def deactivate_older(
    session: AsyncSession, *, position: str | None, department: str | None, contract_type: str | None, keep: UUID
) -> int:
    """Older versions of the same scope stop being picked, but are not deleted."""
    result = await session.execute(
        text(
            """
            UPDATE requirement_sets SET is_active = false
            WHERE position IS NOT DISTINCT FROM :position
              AND department IS NOT DISTINCT FROM :department
              AND contract_type IS NOT DISTINCT FROM :contract_type
              AND id <> :keep AND is_active
            """
        ),
        {"position": position, "department": department, "contract_type": contract_type, "keep": keep},
    )
    return result.rowcount or 0


async def create_set(
    session: AsyncSession,
    *,
    name: str,
    position: str | None,
    department: str | None,
    contract_type: str | None,
    version: int,
    items: list[dict[str, Any]],
    is_active: bool = True,
) -> UUID:
    """Insert one new version of a set with its items. The caller owns the transaction."""
    result = await session.execute(
        text(
            """
            INSERT INTO requirement_sets (name, position, department, contract_type, version, is_active)
            VALUES (:name, :position, :department, :contract_type, :version, :is_active) RETURNING id
            """
        ),
        {
            "name": name,
            "position": position,
            "department": department,
            "contract_type": contract_type,
            "version": version,
            "is_active": is_active,
        },
    )
    set_id = result.scalar_one()
    if items:
        columns = ", ".join(ITEM_COLUMNS)
        placeholders = ", ".join(f":{name}" for name in ITEM_COLUMNS)
        await session.execute(
            text(f"INSERT INTO requirement_items (set_id, {columns}) VALUES (:set_id, {placeholders})"),
            [{"set_id": set_id, **{name: item.get(name) for name in ITEM_COLUMNS}} for item in items],
        )
    return set_id
