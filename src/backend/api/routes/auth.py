"""HTTP binding for authentication. Cookie mechanics live here, rules do not."""

from datetime import UTC, datetime

from fastapi import APIRouter, Response

from backend.api.controllers import auth as controller
from backend.api.dependencies import SessionDep
from backend.api.policies import CurrentUser
from backend.config import get_settings
from backend.models.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    Identity,
    LoginRequest,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, response: Response, session: SessionDep) -> TokenResponse:
    """Verify credentials and set a 7-day HS256 HttpOnly session cookie."""
    token, expires_at, role, first_login, must_change_password = await controller.login(
        session, email=payload.email, password=payload.password
    )
    settings = get_settings()
    response.set_cookie(
        key="access_token",
        value=token,
        max_age=settings.jwt_expire_days * 24 * 60 * 60,
        expires=expires_at,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        path="/",
    )
    return TokenResponse(
        expires_in=int((expires_at - datetime.now(UTC)).total_seconds()),
        role=role,
        first_login=first_login,
        must_change_password=must_change_password,
    )


@router.post("/change-password", response_model=ChangePasswordResponse)
async def change_password(
    payload: ChangePasswordRequest,
    user: CurrentUser,
    response: Response,
    session: SessionDep,
) -> ChangePasswordResponse:
    """Đổi mật khẩu người dùng và làm mới HttpOnly session cookie."""
    token, expires_at = await controller.change_password(
        session,
        user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    settings = get_settings()
    response.set_cookie(
        key="access_token",
        value=token,
        max_age=settings.jwt_expire_days * 24 * 60 * 60,
        expires=expires_at,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        path="/",
    )
    return ChangePasswordResponse()


@router.get("/session", response_model=Identity)
async def session_identity(user: CurrentUser, session: SessionDep) -> Identity:
    """Người đang đăng nhập, cho thanh tiêu đề. Dùng được với cả hai role."""
    return await controller.identity(session, user)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> Response:
    """Xoá cookie phiên. Không cần đăng nhập: thoát luôn được, kể cả khi token đã hết hạn."""
    # Cùng path/samesite/secure với lúc đặt, nếu không trình duyệt xoá một cookie khác (hoặc không xoá gì).
    response.delete_cookie(
        key="access_token",
        httponly=True,
        secure=get_settings().app_env == "production",
        samesite="lax",
        path="/",
    )
    response.status_code = 204
    return response
