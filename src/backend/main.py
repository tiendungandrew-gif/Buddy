import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import text

from backend.agents import access, graph
from backend.api.controllers import employee as employee_controller
from backend.api.errors import install_error_handlers
from backend.api.middleware import AuthenticationMiddleware
from backend.api.routes import router
from backend.config import get_settings
from backend.db import engine

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("%s sẵn sàng (%s)", settings.app_name, settings.app_env)
    original_agent, original_workflow = employee_controller.agent, access.workflow
    try:
        # ponytail: one checkpoint connection; use a pool if concurrent graph writes become slow.
        async with AsyncPostgresSaver.from_conn_string(settings.database_url) as checkpointer:
            await checkpointer.setup()
            employee_controller.agent = graph.build_graph(checkpointer)
            access.workflow = access.build_graph(checkpointer)
            try:
                yield
            finally:
                employee_controller.agent = original_agent
                access.workflow = original_workflow
    finally:
        await engine.dispose()


app = FastAPI(
    title="Onboarding Buddy Agent",
    description="BO-06 — FastAPI + LangGraph + Postgres/pgvector",
    version="0.1.0",
    lifespan=lifespan,
)
install_error_handlers(app)

# Innermost of the two: runs after CORS, so preflight requests never touch auth.
app.add_middleware(AuthenticationMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api/v1")


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    schema.setdefault("components", {}).setdefault("schemas", {})["ErrorResponse"] = {
        "title": "ErrorResponse",
        "type": "object",
        "required": ["error"],
        "properties": {
            "error": {
                "type": "object",
                "required": ["code", "message"],
                "properties": {
                    "code": {"type": "string"},
                    "message": {"type": "string"},
                    "details": {"type": ["array", "null"], "items": {"type": "object"}},
                },
            }
        },
    }
    error_ref = {"$ref": "#/components/schemas/ErrorResponse"}
    for path in schema["paths"].values():
        for operation in path.values():
            if isinstance(operation, dict) and "responses" in operation:
                for code in ("400", "401", "403", "404", "409", "422", "500"):
                    operation["responses"][code] = {
                        "description": "Lỗi chuẩn hóa",
                        "content": {"application/json": {"schema": error_ref}},
                    }
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


@app.get("/health")
async def health() -> dict[str, str]:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        raise HTTPException(503, f"database không kết nối được: {e}") from e
    return {"status": "ok", "env": settings.app_env}
