from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def get_identity(session: AsyncSession, user_id):
    """Tên và chức danh của người đang đăng nhập, cho thanh tiêu đề. Không có bí mật nào ở đây."""
    result = await session.execute(
        text(
            """
            SELECT u.id AS user_id, u.email, u.role, u.must_change_password, s.full_name, s.title, s.department
            FROM users AS u
            JOIN staff AS s ON s.id = u.staff_id
            WHERE u.id = :user_id
            """
        ),
        {"user_id": user_id},
    )
    return result.mappings().one_or_none()


async def get_user_by_email(session: AsyncSession, email: str):
    """Resolve login credentials and the employee mapping in one DB query."""
    result = await session.execute(
        text(
            """
            SELECT u.id AS user_id, u.email, u.password_hash, u.role, u.must_change_password,
                   e.id AS employee_id
            FROM users AS u
            LEFT JOIN employees AS e ON e.staff_id = u.staff_id
            WHERE lower(u.email::text) = lower(:email)
              AND u.is_active = true
            """
        ),
        {"email": email},
    )
    return result.mappings().one_or_none()


async def record_login(session: AsyncSession, user_id: UUID) -> bool:
    first_login = await session.execute(
        text(
            """
            UPDATE users SET last_login_at = now()
            WHERE id = :user_id AND last_login_at IS NULL
            RETURNING id
            """
        ),
        {"user_id": user_id},
    )
    if first_login.scalar_one_or_none() is not None:
        return True
    await session.execute(
        text("UPDATE users SET last_login_at = now() WHERE id = :user_id"),
        {"user_id": user_id},
    )
    return False


async def update_password(session: AsyncSession, *, user_id: UUID, password_hash: str) -> None:
    """Cập nhật mật khẩu mới và gỡ cờ bắt buộc đổi mật khẩu."""
    await session.execute(
        text(
            """
            UPDATE users
            SET password_hash = :password_hash,
                must_change_password = false
            WHERE id = :user_id
            """
        ),
        {"user_id": user_id, "password_hash": password_hash},
    )


async def get_user_password_hash(session: AsyncSession, user_id: UUID) -> str | None:
    result = await session.execute(
        text("SELECT password_hash FROM users WHERE id = :user_id"),
        {"user_id": user_id},
    )
    return result.scalar_one_or_none()
