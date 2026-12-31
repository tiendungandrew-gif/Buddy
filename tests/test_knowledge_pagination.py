import asyncio
from types import SimpleNamespace
from uuid import uuid4

from backend.api.routes import hr


class QueryResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value

    def mappings(self):
        return self

    def all(self):
        return self.value

    def one(self):
        return self.value


class QuerySession:
    def __init__(self, results):
        self.results = iter(results)
        self.calls = []

    async def execute(self, statement, params=None):
        self.calls.append((str(statement), params))
        return QueryResult(next(self.results))


def test_knowledge_documents_limits_and_clamps_pages(monkeypatch):
    monkeypatch.setattr(hr, "get_settings", lambda: SimpleNamespace(operational_organization="BX"))
    pending_id = uuid4()
    session = QuerySession([
        23,
        [{"id": "last", "title": "Policy"}],
        {"staging_count": 3, "pending_count": 2, "pending_changeset_ids": [pending_id]},
        [{"key": "rules", "name": "Rules", "document_count": 23}],
    ])

    result = asyncio.run(hr.knowledge_documents(session, page=99, q=" Policy ", topic="rules"))

    assert result["page"] == 3
    assert result["page_size"] == 10
    assert result["total"] == 23
    assert result["documents"] == [{"id": "last", "title": "Policy"}]
    assert result["pending_count"] == 2
    assert result["pending_changeset_ids"] == [pending_id]
    assert session.calls[0][1] == {"organization": "BX", "query": "policy", "topic": "rules"}
    assert "d.topic_key=:topic" in session.calls[0][0]
    assert "d.topic_key=:topic" in session.calls[1][0]
    assert "strpos(lower(d.title || ' ' || t.name), :query)" in session.calls[1][0]
    assert "LIMIT :limit OFFSET :offset" in session.calls[1][0]
    assert session.calls[1][1] == {"organization": "BX", "query": "policy", "topic": "rules", "limit": 10, "offset": 20}
    assert session.calls[3][1] == {"organization": "BX"}

    empty = QuerySession([
        0, [],
        {"staging_count": 0, "pending_count": 0, "pending_changeset_ids": None},
        [],
    ])
    empty_result = asyncio.run(hr.knowledge_documents(empty, page=9, q="missing", topic=""))
    assert empty_result["page"] == 1
    assert empty_result["total"] == 0
    assert empty_result["pending_changeset_ids"] == []
    assert empty.calls[1][1]["offset"] == 0
