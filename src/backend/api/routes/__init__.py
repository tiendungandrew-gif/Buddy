"""Router aggregation. Mount order mirrors the URL layout, nothing more."""

from fastapi import APIRouter

from backend.api.routes import auth, credentials, department, department_reviews, employee, hr

router = APIRouter()


@router.get("/status", tags=["meta"])
async def agent_status() -> dict[str, str]:
    """Kiểm tra trạng thái agent."""
    return {"status": "ready", "agent": "LangGraph Agent v1.0"}


router.include_router(auth.router)
router.include_router(employee.router)
router.include_router(hr.router)
router.include_router(credentials.router)
router.include_router(department_reviews.router)
router.include_router(department.router)

__all__ = ["router"]
