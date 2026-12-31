"""Login orchestration and password change. Cookie mechanics stay in the route."""

import re
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth import create_access_token, hash_password, verify_password
from backend.domain import Role
from backend.exceptions import BadRequestError, NotFoundError, UnauthenticatedError
from backend.models.auth import AuthenticatedUser, Identity
from backend.repositories.users import (
    get_identity,
    get_user_by_email,
    get_user_password_hash,
    record_login,
    update_password,
)

_BAD_CREDENTIALS = "Email hoặc mật khẩu không đúng"


def validate_password_strength(password: str) -> None:
    """Kiểm tra độ mạnh mật khẩu theo tiêu chuẩn bệnh viện: >= 8 ký tự, có hoa, thường và số."""
    if len(password) < 8:
        raise BadRequestError("Mật khẩu phải có tối thiểu 8 ký tự")
    if not re.search(r"[A-Z]", password):
        raise BadRequestError("Mật khẩu phải chứa ít nhất 1 chữ cái in hoa")
    if not re.search(r"[a-z]", password):
        raise BadRequestError("Mật khẩu phải chứa ít nhất 1 chữ cái in thường")
    if not re.search(r"\d", password):
        raise BadRequestError("Mật khẩu phải chứa ít nhất 1 chữ số")


async def login(
    session: AsyncSession, *, email: str, password: str
) -> tuple[str, datetime, str, bool, bool]:
    """Return a signed token and caller's credentials info, else raise UnauthenticatedError."""
    user = await get_user_by_email(session, email)
    if (
        user is None
        or not Role.allows(user["role"])
        or not verify_password(password, user["password_hash"])
        or (user["role"] == Role.EMPLOYEE and user["employee_id"] is None)
    ):
        raise UnauthenticatedError(_BAD_CREDENTIALS)

    must_change_password = bool(user.get("must_change_password", False))

    token, expires_at = create_access_token(
        user_id=user["user_id"],
        email=user["email"],
        role=user["role"],
        employee_id=user["employee_id"] if user["role"] == Role.EMPLOYEE else None,
        must_change_password=must_change_password,
    )
    first_login = await record_login(session, user["user_id"])
    await session.commit()
    return token, expires_at, user["role"], first_login, must_change_password


async def identity(session: AsyncSession, user: AuthenticatedUser) -> Identity:
    """Who is signed in, for the header. `employee_id` comes from the token, not the lookup."""
    row = await get_identity(session, user.user_id)
    if row is None:
        raise NotFoundError("Tài khoản không tồn tại")
    return Identity.model_validate({**dict(row), "employee_id": user.employee_id})


async def change_password(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    current_password: str,
    new_password: str,
) -> tuple[str, datetime]:
    """Xác thực mật khẩu cũ và đặt mật khẩu mới, trả về token phiên mới đã gỡ cờ bắt buộc."""
    current_hash = await get_user_password_hash(session, user.user_id)
    if not current_hash or not verify_password(current_password, current_hash):
        raise BadRequestError("Mật khẩu hiện tại không chính xác")

    if new_password == current_password:
        raise BadRequestError("Mật khẩu mới không được trùng với mật khẩu hiện tại")

    validate_password_strength(new_password)

    new_hash = hash_password(new_password)
    await update_password(session, user_id=user.user_id, password_hash=new_hash)
    await session.commit()

    # Cấp token mới đã tắt cờ must_change_password
    token, expires_at = create_access_token(
        user_id=user.user_id,
        email=user.email,
        role=user.role,
        employee_id=user.employee_id,
        must_change_password=False,
    )
    return token, expires_at
