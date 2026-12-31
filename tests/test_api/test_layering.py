"""The authentication middleware and the authorization policy layer.

Middleware identifies the caller for every request and never rejects; policies
reject, after routing, where path params are visible.
"""

from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from backend.api.dependencies import get_session
from backend.api.middleware import _token_from_scope, resolve_principal
from backend.auth import ALGORITHM, create_access_token
from backend.config import get_settings
from backend.main import app

USER_A = UUID("11111111-0000-0000-0000-000000000001")
EMPLOYEE_A = UUID("aaaaaaaa-0000-0000-0000-000000000001")
EMPLOYEE_B = UUID("aaaaaaaa-0000-0000-0000-000000000002")


def employee_token() -> str:
    token, _ = create_access_token(user_id=USER_A, email="a@example.test", role="employee", employee_id=EMPLOYEE_A)
    return token


def http_scope(headers: list[tuple[str, str]]) -> dict:
    return {"type": "http", "headers": [(k.encode(), v.encode()) for k, v in headers]}


class EmptySession:
    async def execute(self, statement, params=None):
        raise AssertionError("A rejected request must never reach the database")


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async def override_session():
        yield EmptySession()

    app.dependency_overrides[get_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.pop(get_session, None)


# --- middleware: token extraction ------------------------------------------------


def test_bearer_header_is_read():
    token = employee_token()
    assert _token_from_scope(http_scope([("authorization", f"Bearer {token}")])) == token


def test_session_cookie_is_read_even_beside_other_cookies():
    token = employee_token()
    scope = http_scope([("cookie", f"theme=dark; access_token={token}; lang=vi")])
    assert _token_from_scope(scope) == token


def test_bearer_header_wins_over_the_cookie():
    token = employee_token()
    scope = http_scope([("authorization", f"Bearer {token}"), ("cookie", "access_token=stale")])
    assert _token_from_scope(scope) == token


@pytest.mark.parametrize(
    "headers",
    [[], [("authorization", "Bearer ")], [("authorization", "Basic abc")], [("cookie", "theme=dark")]],
)
def test_absent_or_unusable_credentials_yield_no_token(headers):
    assert _token_from_scope(http_scope(headers)) is None


# --- middleware: principal invariants ---------------------------------------------


def test_malformed_and_missing_tokens_resolve_to_no_principal():
    assert resolve_principal(None) is None
    assert resolve_principal("not-a-jwt") is None


def test_employee_token_without_employee_scope_is_rejected():
    """An employee principal must always carry an employee_id."""
    import jwt

    claims = {"sub": str(USER_A), "email": "a@example.test", "role": "employee", "exp": 2**31}
    token = jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)
    assert resolve_principal(token) is None


def test_hr_token_carrying_an_employee_scope_is_rejected():
    import jwt

    claims = {
        "sub": str(USER_A),
        "email": "hr@example.test",
        "role": "hr",
        "employee_id": str(EMPLOYEE_A),
        "exp": 2**31,
    }
    token = jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)
    assert resolve_principal(token) is None


def test_token_signed_with_another_secret_is_rejected():
    import jwt

    claims = {"sub": str(USER_A), "role": "hr", "exp": 2**31}
    forged = jwt.encode(claims, "an-attacker-secret-that-is-long-enough", algorithm=ALGORITHM)
    assert resolve_principal(forged) is None


# --- middleware never rejects; policies do ----------------------------------------


@pytest.mark.asyncio
async def test_public_routes_stay_reachable_without_credentials(client):
    """Middleware only identifies — it must not gate /status."""
    assert (await client.get("/api/v1/status")).status_code == 200


@pytest.mark.asyncio
async def test_protected_route_without_credentials_returns_the_error_envelope(client):
    response = await client.get("/api/v1/me/checklist")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_wrong_role_returns_forbidden_envelope(client):
    headers = {"Authorization": f"Bearer {employee_token()}"}
    response = await client.get("/api/v1/hr/employees", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_scoped_employee_policy_blocks_another_employees_id(client):
    """Path-param authorization is why this layer runs after routing, not in middleware."""
    headers = {"Authorization": f"Bearer {employee_token()}"}
    denied = await client.get(f"/api/v1/employees/{EMPLOYEE_B}/checklist", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_authorization_runs_before_any_controller_or_database_work(client):
    """EmptySession raises if reached, so a 403 here proves nothing was queried."""
    headers = {"Authorization": f"Bearer {employee_token()}"}
    for path in (f"/api/v1/employees/{uuid4()}/checklist", "/api/v1/hr/readiness"):
        assert (await client.get(path, headers=headers)).status_code == 403
