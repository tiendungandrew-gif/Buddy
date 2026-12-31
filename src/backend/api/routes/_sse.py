"""SSE framing. The only place that knows the `event:`/`data:` wire format."""

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi.responses import StreamingResponse

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
_INTERNAL_ERROR = {"error": {"code": "INTERNAL_ERROR", "message": "Không thể xử lý yêu cầu lúc này"}}


class EventStreamResponse(StreamingResponse):
    media_type = "text/event-stream"


def format_event(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def event_stream(
    events: AsyncIterator[tuple[str, dict[str, Any]]], *, logger, context: str
) -> AsyncIterator[str]:
    """Frame controller events, turning an unexpected failure into one error event.

    The failure is logged with a traceback — the client only ever sees the
    generic message, since the stream may already have delivered answer tokens.
    """
    try:
        async for event, payload in events:
            yield format_event(event, payload)
    except Exception:
        logger.exception("SSE stream failed context=%s", context)
        yield format_event("error", _INTERNAL_ERROR)
