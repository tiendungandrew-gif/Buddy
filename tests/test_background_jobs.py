"""Việc dài chạy nền (nhập tài liệu, trích bộ yêu cầu): request trả lời ngay, FE hỏi lại trạng thái."""

import pytest

from backend.exceptions import InvalidInputError
from backend.services.knowledge.ingest import import_in_background
from backend.services.shared import jobs
from tests.test_api.test_auth_and_isolation import auth_headers, isolated_client  # noqa: F401


class Tasks:
    """BackgroundTasks giả: giữ việc lại để test tự chạy, như Starlette chạy sau khi gửi response."""

    def __init__(self):
        self.queued = []

    def add_task(self, function, *args):
        self.queued.append((function, args))

    async def run_all(self):
        for function, args in self.queued:
            await function(*args)


@pytest.mark.asyncio
async def test_job_is_running_until_the_work_finishes_then_returns_its_result():
    tasks = Tasks()

    async def work():
        return {"status": "done", "count": 3}

    job_id = jobs.start(tasks, work, failure="hỏng")
    assert jobs.status(job_id) == {"status": "running"}
    await tasks.run_all()
    assert jobs.status(job_id) == {"status": "done", "count": 3}


@pytest.mark.asyncio
async def test_domain_error_keeps_its_message_and_unexpected_error_gets_the_generic_one():
    tasks = Tasks()

    async def bad_file():
        raise InvalidInputError("Tệp không phải PDF hợp lệ")

    async def crash():
        raise RuntimeError("stack trace không được tới tay người dùng")

    readable, generic = jobs.start(tasks, bad_file, failure="hỏng"), jobs.start(tasks, crash, failure="hỏng")
    await tasks.run_all()
    assert jobs.status(readable) == {"status": "failed", "message": "Tệp không phải PDF hợp lệ"}
    assert jobs.status(generic) == {"status": "failed", "message": "hỏng"}


@pytest.mark.asyncio
async def test_pruning_old_results_never_drops_a_running_job(monkeypatch):
    monkeypatch.setattr(jobs, "KEEP_FINISHED", 1)
    tasks = Tasks()

    async def work():
        return {"status": "done"}

    running = jobs.start(Tasks(), work, failure="hỏng")  # không bao giờ chạy: vẫn "running"
    finished = [jobs.start(tasks, work, failure="hỏng") for _ in range(3)]
    await tasks.run_all()
    assert jobs.status(running) == {"status": "running"}
    assert [jobs.status(job) for job in finished] == [None, None, {"status": "done"}]


@pytest.mark.asyncio
async def test_import_runs_in_its_own_session_and_reports_done():
    opened = []

    class FakeSession:
        async def __aenter__(self):
            opened.append(self)
            return self

        async def __aexit__(self, *exc):
            return False

    async def importer(session, **kwargs):
        assert session is opened[0] and kwargs == {"filename": "c01.pdf"}
        return {"id": "d1", "status": "staging", "chunks": 5}

    result = await import_in_background(importer, session_factory=FakeSession, filename="c01.pdf")
    assert result == {"id": "d1", "status": "done", "chunks": 5}


@pytest.mark.asyncio
async def test_upload_route_answers_202_at_once_and_the_status_route_reports_the_import(
    isolated_client, monkeypatch,  # noqa: F811
):
    from backend.api.routes import hr

    async def fake_import(importer, **kwargs):
        assert importer is hr.import_document and kwargs["filename"] == "c01.md"
        return {"id": "d1", "status": "done", "chunks": 4}

    monkeypatch.setattr(hr, "import_in_background", fake_import)
    client, _ = isolated_client
    headers, _ = auth_headers(role="hr")
    started = await client.post(
        "/api/v1/hr/knowledge/changesets/00000000-0000-0000-0000-000000000001/documents", headers=headers,
        files={"file": ("c01.md", b"# So tay")},
        data={"title": "Sổ tay", "topic_key": "Nội quy", "version": "v1", "effective_from": "2026-10-01",
              "source_organization": "BX"},
    )
    assert started.status_code == 202 and started.json()["status"] == "running"
    status = await client.get(f"/api/v1/hr/knowledge/import-jobs/{started.json()['job_id']}", headers=headers)
    assert status.json() == {"id": "d1", "status": "done", "chunks": 4}
    missing = await client.get("/api/v1/hr/knowledge/import-jobs/00000000-0000-0000-0000-000000000009",
                               headers=headers)
    assert missing.status_code == 404
