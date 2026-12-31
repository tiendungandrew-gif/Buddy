"""Password hashing and signed JWT helpers for API authentication."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import bcrypt
import jwt

from backend.config import get_settings
from backend.domain import Role

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


# Google-style: bỏ ký tự dễ nhầm (0/O, 1/l/I), mỗi nhóm có ít nhất một ký tự.
_PASSWORD_LOWER = "abcdefghjkmnpqrstuvwxyz"
_PASSWORD_UPPER = "ABCDEFGHJKMNPQRSTUVWXYZ"
_PASSWORD_DIGITS = "23456789"
_PASSWORD_SYMBOLS = "!@#$%^&*?-_=+"


def generate_initial_password(length: int = 16) -> str:
    """Mật khẩu khởi tạo kiểu Google gợi ý: `secrets`, đủ 4 nhóm ký tự.

    Sinh một mật khẩu riêng cho mỗi tài khoản OB lúc commit lô nhập. Plaintext
    chỉ lộ một lần trong response trả cho HR; server chỉ lưu bcrypt hash.
    """
    if length < 12:
        raise ValueError("Độ dài tối thiểu 12 ký tự")
    parts = [secrets.choice(group) for group in (_PASSWORD_LOWER, _PASSWORD_UPPER, _PASSWORD_DIGITS, _PASSWORD_SYMBOLS)]
    alphabet = _PASSWORD_LOWER + _PASSWORD_UPPER + _PASSWORD_DIGITS + _PASSWORD_SYMBOLS
    parts += [secrets.choice(alphabet) for _ in range(length - 4)]
    secrets.SystemRandom().shuffle(parts)
    return "".join(parts)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


def create_access_token(
    *, user_id: UUID, email: str, role: Role, employee_id: UUID | None, must_change_password: bool = False
) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=get_settings().jwt_expire_days)
    claims: dict[str, str | int | bool] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "must_change_password": must_change_password,
    }
    if employee_id is not None:
        claims["employee_id"] = str(employee_id)
    token = jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)
    return token, expires_at


def decode_access_token(token: str) -> dict[str, object]:
    return jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
