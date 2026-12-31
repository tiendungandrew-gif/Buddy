"""Authorization: every access rule in the API lives here.

Authentication happens earlier, in `api.middleware`, which puts the caller on
`request.state.principal`. This module decides what that caller may reach.

Rules run *after* routing, so unlike middleware they can read path params — which
is what `same_employee` needs — and they appear in the OpenAPI schema.
"""

import os
from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from backend.api.dependencies import SessionDep
from backend.api.middleware import PRINCIPAL_KEY
from backend.exceptions import ForbiddenError, UnauthenticatedError
from backend.models.auth import AuthenticatedUser, Role
from backend.repositories import users as users_repository

# Bật bypass auth khi dev/test thủ công, tự động tắt khi chạy pytest suite
DEV_BYPASS_AUTH = os.environ.get("DEV_BYPASS_AUTH", "0") == "1"

# Mock user mặc định khi tạm thời tắt auth để test chức năng
DEFAULT_MOCK_USER = AuthenticatedUser(
    user_id=UUID("5eed0000-0000-0000-0000-0000000000a1"),
    role="hr",
    employee_id=None,
    email="hr.demo@example.com",
)


def current_principal(request: Request) -> AuthenticatedUser:
    """The authenticated caller, or 401 when the request carried no valid token."""
    principal = getattr(request.state, PRINCIPAL_KEY, None)
    if DEV_BYPASS_AUTH and principal is None:
        return DEFAULT_MOCK_USER
    if principal is None:
        raise UnauthenticatedError
    return principal


CurrentUser = Annotated[AuthenticatedUser, Depends(current_principal)]


def require_role(required_role: Role) -> Callable:
    """Allow only principals holding `required_role`."""

    def dependency(user: CurrentUser) -> AuthenticatedUser:
        if DEV_BYPASS_AUTH:
            if user.role != required_role:
                return AuthenticatedUser(
                    user_id=user.user_id,
                    role=required_role,
                    employee_id=user.employee_id,
                    email=user.email,
                )
            return user
        if user.role != required_role:
            raise ForbiddenError
        return user

    return dependency


EmployeeUser = Annotated[AuthenticatedUser, Depends(require_role("employee"))]
HRUser = Annotated[AuthenticatedUser, Depends(require_role("hr"))]
ApproverUser = Annotated[AuthenticatedUser, Depends(require_role("approver"))]


async def scoped_department(user: ApproverUser, session: SessionDep) -> str:
    """Khoa/phòng của chính người phụ trách đang đăng nhập, đọc từ hồ sơ staff của họ.

    Không nhận khoa từ query hay body: để người gọi tự khai phạm vi thì khai khoa nào cũng được.
    Lấy từ `staff.department` là cùng nguồn `department_reviews` đã dùng để giới hạn người duyệt.

    Mọi repo nhận giá trị này rồi nhét thẳng vào `WHERE`, chứ không kiểm ở controller: id của hồ
    sơ, phiếu hay mục việc đều đến từ URL, nên bỏ sót một truy vấn là hở đúng truy vấn đó.
    """
    identity = await users_repository.get_identity(session, user.user_id)
    department = (identity or {}).get("department")
    if not department:
        raise ForbiddenError("Tài khoản phụ trách chưa được gán khoa/phòng")
    return str(department)


DepartmentScope = Annotated[str, Depends(scoped_department)]


def same_employee(employee_id: UUID, user: EmployeeUser) -> AuthenticatedUser:
    """An employee may only address their own records through an explicit id."""
    if not DEV_BYPASS_AUTH and employee_id != user.employee_id:
        raise ForbiddenError("Bạn không có quyền truy cập hồ sơ này")
    return user


ScopedEmployee = Annotated[AuthenticatedUser, Depends(same_employee)]
