"""HTTP binding of /hr/intake-batches: role gate, status codes, background scheduling (spec hr-intake)."""

from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from backend.api.controllers import intake as controller
from backend.api.dependencies import get_session
from backend.api.routes import hr as hr_routes
from backend.auth import create_access_token
from backend.main import app
from backend.models.intake import CommitRowResult

from .builders import docx, roster_row, xlsx
from .fake_store import FakeStore

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def headers(role: str) -> dict[str, str]:
    token, _ = create_access_token(
        user_id=uuid4(),
        email=f"{role}@example.test",
        role=role,
        employee_id=uuid4() if role == "employee" else None,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def client(monkeypatch):
    store = FakeStore().install(monkeypatch)
    scheduled = []

    async def record(batch_id, **_):
        scheduled.append(batch_id)

    monkeypatch.setattr(controller, "process_batch", record)

    class NoDb:
        async def rollback(self):
            pass

    async def session():
        yield NoDb()

    app.dependency_overrides[get_session] = session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http, store, scheduled
    app.dependency_overrides.pop(get_session, None)


def upload_files(cv_name="nam.docx", cv_data=None):
    return [
        ("roster", ("ds.xlsx", xlsx([roster_row(**{"File CV": cv_name})]), XLSX)),
        (
            "cvs",
            (
                cv_name,
                cv_data or docx("Điều dưỡng 5 năm tại khoa Ngoại, BV Đa khoa Y, TP.HCM"),
                "application/octet-stream",
            ),
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/hr/intake-batches"),
        ("get", "/api/v1/hr/intake-batches/{id}"),
        ("get", "/api/v1/hr/intake-batches/{id}/items/{id}/photo"),
        ("patch", "/api/v1/hr/intake-batches/{id}/items/{id}"),
        ("post", "/api/v1/hr/intake-batches/{id}/commit"),
        ("post", "/api/v1/hr/intake-batches/{id}/reprocess"),
    ],
)
async def test_every_intake_route_is_hr_only(client, method, path):
    http, store, _ = client
    response = await getattr(http, method)(path.format(id=uuid4()), headers=headers("employee"))
    assert response.status_code == 403
    assert store.batches == {}


@pytest.mark.asyncio
async def test_upload_returns_202_and_schedules_planning(client):
    http, store, scheduled = client
    response = await http.post("/api/v1/hr/intake-batches", headers=headers("hr"), files=upload_files())
    assert response.status_code == 202
    batch_id = response.json()["batch_id"]
    assert scheduled == [store.batches and next(iter(store.batches))] and str(scheduled[0]) == batch_id


@pytest.mark.asyncio
async def test_wrong_cv_type_is_400_and_stores_nothing(client):
    http, store, scheduled = client
    response = await http.post(
        "/api/v1/hr/intake-batches", headers=headers("hr"), files=upload_files("virus.exe", b"MZ")
    )
    assert response.status_code == 400
    assert store.batches == {} and scheduled == []


@pytest.mark.asyncio
async def test_missing_column_is_422_naming_it(client):
    http, _, _ = client
    bad = [("roster", ("ds.xlsx", xlsx([["x"]], header=["Họ tên"]), XLSX))]
    response = await http.post("/api/v1/hr/intake-batches", headers=headers("hr"), files=bad)
    assert response.status_code == 422 and "ngay_bat_dau" in response.json()["error"]["message"]


@pytest.mark.asyncio
async def test_editing_a_created_row_is_409(client):
    http, store, _ = client
    await http.post("/api/v1/hr/intake-batches", headers=headers("hr"), files=upload_files())
    [item_id] = store.items
    batch_id = store.items[item_id]["batch_id"]
    store.items[item_id].update(status="created", created_employee_id=uuid4(), cv_text=None)
    response = await http.patch(
        f"/api/v1/hr/intake-batches/{batch_id}/items/{item_id}", headers=headers("hr"), json={"action": "reject"}
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_unknown_batch_is_404(client):
    http, _, _ = client
    response = await http.get(f"/api/v1/hr/intake-batches/{uuid4()}", headers=headers("hr"))
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_commit_route_sends_each_created_employee_email(client, monkeypatch):
    http, _, _ = client
    batch_id, item_id = uuid4(), uuid4()
    sent = []

    async def commit(*_):
        return [CommitRowResult(item_id=item_id, status="created", employee_id=uuid4(),
                                login_email="new@buddy.vn", initial_password="temporary")]

    class MailSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    async def send(_, *, batch_id, item_id, initial_password=None):
        sent.append((batch_id, item_id, initial_password))
        return "sent", None, initial_password

    monkeypatch.setattr(controller, "commit_batch", commit)
    monkeypatch.setattr(hr_routes, "Session", MailSession)
    monkeypatch.setattr(hr_routes.welcome_email, "send_for_item", send)
    response = await http.post(f"/api/v1/hr/intake-batches/{batch_id}/commit", headers=headers("hr"))
    assert response.status_code == 200
    assert sent == [(batch_id, item_id, "temporary")]
    assert response.json()[0]["email_status"] == "sent"
