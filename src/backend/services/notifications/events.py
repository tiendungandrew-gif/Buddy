"""In-memory event bus để phát sự kiện realtime (SSE) cho từng nhân viên."""

import asyncio
import logging
from collections import defaultdict
from typing import Any
from uuid import UUID

logger = logging.getLogger(__name__)

# Map từ employee_id -> tập hợp các asyncio.Queue của các tab/thiết bị đang mở
_listeners: dict[UUID, set[asyncio.Queue]] = defaultdict(set)


async def subscribe_employee(employee_id: UUID) -> asyncio.Queue:
    """Đăng ký nhận sự kiện realtime cho một nhân viên."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    _listeners[employee_id].add(queue)
    logger.debug("Employee %s subscribed to realtime events (active listeners: %d)", employee_id, len(_listeners[employee_id]))
    return queue


async def unsubscribe_employee(employee_id: UUID, queue: asyncio.Queue) -> None:
    """Hủy đăng ký nhận sự kiện khi kết nối đóng."""
    if employee_id in _listeners:
        _listeners[employee_id].discard(queue)
        if not _listeners[employee_id]:
            del _listeners[employee_id]
    logger.debug("Employee %s unsubscribed from realtime events", employee_id)


def notify_employee(employee_id: UUID, event_type: str = "checklist_updated", payload: dict[str, Any] | None = None) -> None:
    """Phát sự kiện đến tất cả các phiên đang mở của nhân viên (đồng bộ hoặc bất đồng bộ)."""
    if employee_id not in _listeners:
        return

    event_data = {"type": event_type, "payload": payload or {}}
    for queue in list(_listeners[employee_id]):
        try:
            queue.put_nowait(event_data)
        except asyncio.QueueFull:
            logger.warning("Event queue full for employee %s, dropping event %s", employee_id, event_type)
        except Exception as e:
            logger.error("Failed to enqueue event for employee %s: %s", employee_id, e)
