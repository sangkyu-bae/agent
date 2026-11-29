"""agent-reasoning-effort §4.1 (T12): 모델 목록 응답의 reasoning_efforts 는 정책 계산값."""
from datetime import datetime, timezone

import pytest

from src.application.llm_model.schemas import LlmModelResponse
from src.domain.llm_model.entity import LlmModel


def _model(provider: str, name: str, base_url: str | None = None) -> LlmModel:
    now = datetime.now(timezone.utc)
    return LlmModel(
        id="m", provider=provider, model_name=name, display_name=name,
        description=None, api_key_env="K", max_tokens=None, is_active=True,
        is_default=False, created_at=now, updated_at=now, base_url=base_url,
    )


@pytest.mark.parametrize("provider,name,expected", [
    ("anthropic", "claude-sonnet-5-5", ["low", "medium", "high", "xhigh", "max"]),
    ("openai", "gpt-5.1", ["none", "low", "medium", "high"]),
    ("openai", "gpt-4o", []),
    ("ollama", "qwen3:8b", []),
])
def test_reasoning_efforts_computed(provider, name, expected):
    assert LlmModelResponse.from_domain(_model(provider, name)).reasoning_efforts == expected


def test_self_host_has_none():
    resp = LlmModelResponse.from_domain(_model("openai", "gpt-5.1", "http://x/v1"))
    assert resp.reasoning_efforts == []
