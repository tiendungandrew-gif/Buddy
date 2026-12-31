"""Auth — JWT HS256, hạn 7 ngày (PRD §11.1)."""

from pydantic import Field


class AuthSection:
    jwt_secret: str = Field(default="dev-only-change-me-insecure-local-secret", min_length=32)
    jwt_expire_days: int = 7
