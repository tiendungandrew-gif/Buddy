from unittest.mock import AsyncMock

import psycopg
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.main import app


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture(scope="session")
def db():
    """Test chạm DB thì bỏ qua khi chưa dựng Postgres — xem `make setup`."""
    try:
        psycopg.connect(get_settings().database_url, connect_timeout=2).close()
    except psycopg.Error as e:
        pytest.skip(f"Không có Postgres: {e}")


@pytest.fixture
def mock_llm():
    """Mock LLM to avoid calling OpenAI during tests.

    Usage in test:
        def test_something(mock_llm):
            # LLM calls will return mock response instead of hitting OpenAI
            ...
    """
    mock = AsyncMock()
    mock.ainvoke.return_value = AsyncMock(content="Mocked LLM response")
    return mock


@pytest.fixture(autouse=True)
def _llm_routing_from_code_defaults(monkeypatch):
    """Tests never follow the developer's .env LLM timeout."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_timeout_seconds", 30)
    monkeypatch.setattr(settings, "plan_evidence_enabled", False)  # evidence is opt-in per test


@pytest.fixture(autouse=True)
def _fresh_ocr_cache():
    """OCR cache theo hash PDF: nhiều test dùng chung một PDF giả nhưng mock OCR khác nhau."""
    from backend.services.pipeline import extract

    extract._OCR_CACHE.clear()


@pytest.fixture(autouse=True)
def _no_real_model_calls(monkeypatch):
    """Không test nào được gọi OpenAI thật (chậm, tốn phí, phụ thuộc mạng): test cần LLM/embedding phải tự
    cấp bản giả. Chặn ở chỗ tạo client nên mọi đường gọi — kể cả import bên trong hàm như `rewrite_query`
    — đều đi qua đây, thay vì âm thầm gọi API bằng khoá trong .env."""
    import langchain_openai

    from backend.services.shared import llm

    def blocked(*args, **kwargs):
        raise RuntimeError("Test không được gọi model thật — hãy monkeypatch get_llm/provider")

    monkeypatch.setattr(llm, "ChatOpenAI", blocked)
    monkeypatch.setattr(langchain_openai, "OpenAIEmbeddings", blocked)
