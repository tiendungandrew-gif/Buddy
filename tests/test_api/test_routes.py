from uuid import UUID

import pytest

from backend.auth import create_access_token


@pytest.mark.asyncio
async def test_health(client, db):  # db: bỏ qua khi chưa dựng Postgres
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_chat_empty_message(client):
    token, _ = create_access_token(
        user_id=UUID("11111111-0000-0000-0000-000000000001"),
        email="a@example.test",
        role="employee",
        employee_id=UUID("aaaaaaaa-0000-0000-0000-000000000001"),
    )
    response = await client.post("/api/v1/chat", headers={"Authorization": f"Bearer {token}"}, json={"message": ""})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_agent_status(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 200
