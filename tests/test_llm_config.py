"""Chat LLM routing: OpenAI duy nhất, small/large theo MODEL_SMALL/MODEL_LARGE."""

from backend.config import Settings
from backend.services.shared import llm


def use(monkeypatch, **env):
    # Chỉ dựng client để đọc cấu hình, không gọi mạng: dùng lại lớp thật mà conftest chặn.
    from langchain_openai import ChatOpenAI

    monkeypatch.setattr(llm, "ChatOpenAI", ChatOpenAI)
    for key in ("OPENAI_API_KEY", "MODEL_SMALL", "MODEL_LARGE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=None)
    monkeypatch.setattr(llm, "get_settings", lambda: settings)


def test_small_and_large_tiers_use_their_models(monkeypatch):
    use(monkeypatch, OPENAI_API_KEY="sk-openai")
    small = llm.get_llm("small")
    assert small.model_name == "gpt-6-luna"
    assert small.openai_api_key.get_secret_value() == "sk-openai"
    large = llm.get_llm("large")
    assert large.model_name == "gpt-6-luna" and large.openai_api_key.get_secret_value() == "sk-openai"
    assert large.reasoning_effort == "none" and large.temperature is None


def test_default_tier_is_small(monkeypatch):
    use(monkeypatch, OPENAI_API_KEY="sk-openai", MODEL_SMALL="gpt-4o-mini")
    assert llm.get_llm().model_name == "gpt-4o-mini"


def test_non_default_model_uses_temperature(monkeypatch):
    use(monkeypatch, OPENAI_API_KEY="sk-openai", MODEL_LARGE="gpt-4o")
    large = llm.get_llm("large")
    assert large.model_name == "gpt-4o" and large.temperature == 0.3
    assert large.reasoning_effort is None


def test_structured_output_uses_langchain_default(monkeypatch):
    """Không còn json_mode riêng: OpenAI dùng json_schema strict mặc định."""
    from backend.models.intake import ProposedPlan

    use(monkeypatch)
    seen = {}

    class FakeModel:
        def with_structured_output(self, schema, method=None, **kwargs):
            seen["method"] = method
            seen["schema"] = schema
            return schema

    assert llm.structured(FakeModel(), ProposedPlan) is ProposedPlan
    assert seen["method"] is None and seen["schema"] is ProposedPlan
