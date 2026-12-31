"""Việc dài chạy nền, FE hỏi lại trạng thái — để request trả lời ngay thay vì giữ tới khi proxy ngắt (504).

Trạng thái: {"status": "running"} → kết quả của việc (có "status" khác "running") hoặc
{"status": "failed", "message": ...}. Lỗi nghiệp vụ (`DomainError`) giữ nguyên câu cho người dùng đọc.

ponytail: lưu trong RAM của một tiến trình — đúng với uvicorn một worker (Dockerfile). Chạy nhiều
worker hoặc cần sống qua restart thì chuyển sang bảng jobs trong DB.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from backend.exceptions import DomainError

logger = logging.getLogger(__name__)
_jobs: dict[str, dict[str, Any]] = {}
KEEP_FINISHED = 100  # đủ cho FE hỏi lại vài lượt sau khi xong; việc đang chạy không bao giờ bị xoá


def start(background_tasks: Any, run: Callable[[], Awaitable[dict[str, Any]]], *, failure: str) -> str:
    """Đăng ký `run` chạy sau khi response đã gửi; trả job_id để hỏi `status`."""
    job_id = str(uuid4())
    _jobs[job_id] = {"status": "running"}
    background_tasks.add_task(_run, job_id, run, failure)
    return job_id


def status(job_id: str) -> dict[str, Any] | None:
    return _jobs.get(job_id)


async def _run(job_id: str, run: Callable[[], Awaitable[dict[str, Any]]], failure: str) -> None:
    try:
        _jobs[job_id] = await run()
    except DomainError as exc:  # tệp hỏng, embedding lỗi…: câu đã viết cho người dùng
        _jobs[job_id] = {"status": "failed", "message": exc.message}
    except Exception:
        logger.exception("background_job_failed", extra={"job_id": job_id})
        _jobs[job_id] = {"status": "failed", "message": failure}
    finally:
        finished = [key for key, value in _jobs.items() if value.get("status") != "running"]
        for old_id in finished[:-KEEP_FINISHED]:
            _jobs.pop(old_id, None)
