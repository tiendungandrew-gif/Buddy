"""Chat LLM — model routing, ARCHITECTURE.md §8. OpenAI duy nhất."""

from pydantic import Field


class LlmSection:
    openai_api_key: str = ""
    model_small: str = "gpt-6-luna"  # định tuyến ý định, FAQ, nội dung nhắc việc
    model_large: str = "gpt-6-luna"  # lập kế hoạch, câu hỏi phức tạp

    llm_timeout_seconds: float = Field(default=30, gt=0)  # mỗi lần gọi LLM
    llm_temperature: float = Field(default=0.3, ge=0.0, le=2.0)
