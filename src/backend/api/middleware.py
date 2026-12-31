"""Authentication middleware: resolve the caller once, for every request.

Pure ASGI rather than `BaseHTTPMiddleware`: the latter wraps every request in a
task group plus a memory-object-stream pair, measured at ~170us/request against
~9us here. It streams SSE correctly, so this is a cost choice, not a correctness
one — and this middleware runs on every request, including the cheap ones.

This layer only *identifies* the caller and never rejects anyone — public routes
(`/health`, `/auth/login`) must stay reachable. Rejecting is authorization, and
lives in `api.policies`, which runs after routing and can see path params.
"""

from uuid import UUID

import jwt
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.auth import decode_access_token
from backend.domain import Role
from backend.models.auth import AuthenticatedUser

PRINCIPAL_KEY = "principal"


def _token_from_scope(scope: Scope) -> str | None:
    """Bearer header wins over the session cookie, matching the previous behaviour."""
    headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope.get("headers", [])}
    authorization = headers.get("authorization", "")
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == "access_token" and value:
            return value
    return None


def resolve_principal(token: str | None) -> AuthenticatedUser | None:
    """Decode a token into a principal, or None when absent, expired or malformed.

    The role/employee_id invariants are enforced here so no downstream layer has
    to re-check that an employee principal actually carries an employee scope.
    """
    if token is None:
        return None
    try:
        claims = decode_access_token(token)
        role = claims["role"]
        if not Role.allows(role):
            return None
        raw_employee_id = claims.get("employee_id")
        employee_id = UUID(str(raw_employee_id)) if raw_employee_id is not None else None
        if (role == Role.EMPLOYEE and employee_id is None) or (role != Role.EMPLOYEE and employee_id is not None):
            return None
        return AuthenticatedUser(
            user_id=UUID(str(claims["sub"])),
            role=role,
            employee_id=employee_id,
            email=str(claims.get("email", "")),
            must_change_password=bool(claims.get("must_change_password", False)),
        )
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        return None


class AuthenticationMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope.setdefault("state", {})[PRINCIPAL_KEY] = resolve_principal(_token_from_scope(scope))
        await self.app(scope, receive, send)


__all__ = ["PRINCIPAL_KEY", "AuthenticationMiddleware", "resolve_principal"]
