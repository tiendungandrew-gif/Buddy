"""Console của trưởng khoa: đúng những gì HR thấy, nhưng chỉ của khoa mình.

Prefix `/approver` dùng chung với `/approver/department-reviews` đã có, và trùng luôn với đường
trang ở FE (`app/approver/...`) — nên một tham số `basePath` đủ cho cả gọi API và dựng liên kết.

Vì sao là một router RIÊNG chứ không mở chốt `require_role("hr")` của `/hr`: router đó có khoảng
bốn mươi endpoint, trong đó có nhập lô nhân sự, bộ yêu cầu bắt buộc và vô hiệu hoá tài khoản. Mở
ra rồi chặn lại từng cái là mặc định-cho-phép — quên một cái là hở một cái, và cái bị quên không
báo lỗi gì. Ở đây mặc định là không có gì: endpoint nào viết vào file này thì mới với tới được.

Phạm vi KHÔNG đến từ request. `DepartmentScope` đọc `staff.department` của chính người đăng nhập
rồi mọi repo nhét giá trị đó vào `WHERE`. Mọi id ở đây (`employee_id`, `approval_id`) đều đến từ
URL, nên hồ sơ ngoài khoa phải *trượt mệnh đề WHERE* và trả 404 — không dựa vào một lớp kiểm tra
ở controller, vì lớp đó chỉ cần bỏ sót một truy vấn là hở đúng truy vấn đó.
"""

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from backend.api.controllers import hr as controller
from backend.api.dependencies import SessionDep
from backend.api.policies import ApproverUser, DepartmentScope, require_role
from backend.domain import ApprovalStatus
from backend.exceptions import NotFoundError
from backend.models.api import ApprovalDecision, EmployeeDetail, EmployeeSummary
from backend.repositories import employees as employees_repository
from backend.repositories import hr as hr_repository
from backend.repositories.onboarding import list_checklist
from backend.services.plans.progress import learning_progress

router = APIRouter(prefix="/approver", tags=["department"], dependencies=[Depends(require_role("approver"))])

#: Phiếu trưởng khoa được thấy và quyết. `policy_exception` KHÔNG có ở đây: ngoại lệ chính sách
#: là việc của HR, và trưởng khoa thường chính là người xin ngoại lệ — người xin tự duyệt thì
#: chốt chặn không còn nghĩa gì. Một phiếu nhìn thấy được là một phiếu bấm duyệt được, nên danh
#: sách này dùng cho cả truy vấn đọc và câu UPDATE.
DECIDABLE_KINDS = ("system_access", "access_revoke", "plan_change")


@router.get("/overview")
async def overview(user: ApproverUser, session: SessionDep, department: DepartmentScope) -> dict[str, Any]:
    """Trang chủ của trưởng khoa: người mới của khoa, phiếu chờ, và ai đang cần người kèm.

    `needs_support` là thứ HR thấy nhưng không kèm được: "hết lượt tự ôn" hay "quá hạn" phải tới
    người phụ trách chuyên môn. Gộp sẵn ở đây để nó là việc đầu tiên nhìn thấy, không phải thứ
    phải mở từng hồ sơ mới biết.
    """
    roster = await employees_repository.list_summaries(session, department=department)
    approvals = await hr_repository.list_approvals(
        session, ApprovalStatus.PENDING.value, department=department, kinds=DECIDABLE_KINDS,
    )
    support: list[dict[str, Any]] = []
    for row in roster:
        checklist = [dict(item) for item in await list_checklist(session, row["id"])]
        progress = learning_progress(checklist)
        support.extend(
            {**entry, "employee_id": str(row["id"]), "full_name": row["full_name"]}
            for entry in progress["needs_support"]
        )
    return {
        "department": department,
        "employees": len(roster),
        "overdue": sum(row["overdue_count"] for row in roster),
        "pending_approvals": len(approvals),
        "needs_support": support,
    }


@router.get("/employees", response_model=list[EmployeeSummary])
async def employees(
    session: SessionDep, department: DepartmentScope,
    employee_status: str | None = Query(default=None, alias="status"),
) -> list[EmployeeSummary]:
    """Roster của khoa. Không nhận tham số `department`: phạm vi do tài khoản quyết định."""
    return await controller.list_employees(session, department=department, status=employee_status, raw_filter=None)


@router.get("/employees/{employee_id}", response_model=EmployeeDetail)
async def employee_detail(
    employee_id: UUID, session: SessionDep, department: DepartmentScope,
) -> EmployeeDetail:
    """Hồ sơ một người của khoa. Người khoa khác trả 404 — không tồn tại với tài khoản này."""
    return await controller.get_employee_detail(session, employee_id, department=department)


@router.get("/employees/{employee_id}/photo")
async def employee_photo(employee_id: UUID, session: SessionDep, department: DepartmentScope) -> Response:
    """Ảnh thẻ cũng là hồ sơ cá nhân, nên nó chịu đúng phạm vi của hồ sơ."""
    return Response(
        await employees_repository.get_photo(session, employee_id, department=department),
        media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/approvals")
async def approvals(
    session: SessionDep, department: DepartmentScope,
    approval_status: str = Query(default=ApprovalStatus.PENDING.value, alias="status",
                                 pattern=ApprovalStatus.pattern()),
) -> list[dict[str, Any]]:
    return await hr_repository.list_approvals(
        session, approval_status, department=department, kinds=DECIDABLE_KINDS,
    )


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: UUID, payload: ApprovalDecision, user: ApproverUser, session: SessionDep,
    department: DepartmentScope,
) -> dict[str, Any]:
    """Quyết một phiếu của khoa mình.

    Không đi qua `controller.decide_approval`: hàm đó có nhánh phát lại quyết định cũ và nhánh
    gọi agent cấp quyền, chạy mà không biết phạm vi nào. Ở đây phạm vi nằm trong chính câu
    `UPDATE`, nên phiếu khoa khác hoặc `kind` ngoài danh sách đều không khớp và trả 404.
    """
    decided = await hr_repository.decide_approval(
        session, approval_id=approval_id,
        status="approved" if payload.decision == "approve" else "rejected",
        reason=payload.reason, actor_user_id=user.user_id,
        department=department, kinds=DECIDABLE_KINDS,
    )
    if decided is None:
        raise NotFoundError("Phiếu không còn chờ duyệt, không thuộc khoa của bạn, hoặc không thuộc quyền bạn quyết")
    return decided


@router.get("/readiness")
async def readiness(
    session: SessionDep, department: DepartmentScope,
    on_date: date | None = Query(default=None, alias="date"),
) -> dict[str, Any]:
    """Ai của khoa nhận việc vào một ngày, kèm số việc còn mở."""
    target = on_date or date.today()
    return {
        "date": target.isoformat(),
        "employees": await employees_repository.list_starting_on(session, target, department=department),
    }
