"""Chat thread persistence, scoped to one employee's own thread."""

import json
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

HISTORY_PAGE_SIZE = 50


async def append_message(
    session: AsyncSession,
    employee_id: UUID,
    role: str,
    content: str,
    citations: list | None = None,
    *,
    status: str | None = None,
    warning: str | None = None,
    contact_hr: bool = False,
) -> UUID:
    """Upsert the employee's single thread and append one message to it.

    `status`, `warning` và `contact_hr` là quyết định của agent cho lượt đó. Lưu cùng tin nhắn
    để tải lại lịch sử vẫn còn cảnh báo và nút chuyển HR, thay vì phải suy ra từ nội dung.
    """
    result = await session.execute(
        text(
            """
            INSERT INTO threads (employee_id) VALUES (:employee_id)
            ON CONFLICT (employee_id) DO UPDATE SET employee_id = EXCLUDED.employee_id
            RETURNING id
            """
        ),
        {"employee_id": employee_id},
    )
    thread_id = result.scalar_one()
    await session.execute(
        text(
            """
            INSERT INTO messages (thread_id, role, content, citations, status, warning, contact_hr)
            VALUES (:thread_id, :role, :content, CAST(:citations AS jsonb), :status, :warning, :contact_hr)
            """
        ),
        {
            "thread_id": thread_id,
            "role": role,
            "content": content,
            "citations": json.dumps(citations or []),
            "status": status,
            "warning": warning,
            "contact_hr": contact_hr,
        },
    )
    await session.commit()
    return thread_id


async def list_history(session: AsyncSession, employee_id: UUID, *, cursor: int | None = None) -> list[dict]:
    """Newest-first page of the employee's own messages, keyed on a descending id cursor."""
    result = await session.execute(
        text(
            """
            SELECT m.id, m.role, m.content, m.citations, m.status, m.warning, m.contact_hr, m.created_at
            FROM messages AS m
            JOIN threads AS t ON t.id = m.thread_id
            WHERE t.employee_id = :employee_id
              AND (CAST(:cursor AS int) IS NULL OR m.id < :cursor)
            ORDER BY m.id DESC
            LIMIT :limit
            """
        ),
        {"employee_id": employee_id, "cursor": cursor, "limit": HISTORY_PAGE_SIZE},
    )
    return [dict(row) for row in result.mappings().all()]
