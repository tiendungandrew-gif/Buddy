from typing import Any, Literal

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from backend.config import get_settings


def get_llm(tier: Literal["small", "large"] = "small") -> ChatOpenAI:
    """Model routing (ARCHITECTURE §8): small for routing/FAQ/extraction, large for planning.

    OpenAI duy nhất. `model_small` / `model_large` đổi bằng env MODEL_SMALL / MODEL_LARGE.
    """
    settings = get_settings()
    model_name = settings.model_large if tier == "large" else settings.model_small
    options = {"reasoning_effort": "none"} if model_name == "gpt-6-luna" else {"temperature": settings.llm_temperature}
    return ChatOpenAI(model=model_name, api_key=settings.openai_api_key, max_retries=1, **options)


def structured(llm: Any, schema: type[BaseModel]) -> Any:
    """`llm.with_structured_output(schema)` với mặc định của langchain (json_schema strict)."""
    return llm.with_structured_output(schema)
