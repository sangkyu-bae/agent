"""LLMFactory: 추론 강도(reasoning effort) provider 별 전달.

Design Ref: agent-reasoning-effort §8.2 T3~T7.
- Claude 는 `output_config={"effort": x}` 로 보낸다. langchain 의 `reasoning_effort`
  필드는 xhigh 지원 모델에서 thinking(adaptive+summarized)을 자동으로 켜서
  응답 형태가 바뀌므로 쓰지 않는다(langchain-anthropic 1.6.1 확인).
- 미지원 모델·None 이면 이전과 같은 요청이다(Plan SC-1).
"""
import os
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from src.domain.llm_model.entity import LlmModel
from src.infrastructure.llm.llm_factory import LLMFactory

_ENV = {"ANTHROPIC_API_KEY": "a", "OPENAI_API_KEY": "o"}


def _model(provider: str, name: str, base_url: str | None = None) -> LlmModel:
    now = datetime.now(timezone.utc)
    env = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
    return LlmModel(
        id="m", provider=provider, model_name=name, display_name=name,
        description=None, api_key_env=env.get(provider, "X_KEY"), max_tokens=None,
        is_active=True, is_default=False, created_at=now, updated_at=now,
        base_url=base_url,
    )


def _create(provider, name, effort=None, temperature=0.3, base_url=None):
    with patch.dict(os.environ, _ENV):
        model = _model(provider, name, base_url)
        if effort is None:
            return LLMFactory().create(model, temperature)
        return LLMFactory().create(model, temperature, reasoning_effort=effort)


# ── T3: effort 없으면 이전과 같다 ─────────────────────────────────────────


@pytest.mark.parametrize("name", ["claude-sonnet-5-5", "claude-sonnet-4-6"])
def test_anthropic_without_effort_unchanged(name):
    chat = _create("anthropic", name)
    payload = chat._get_request_payload("hi")
    assert "output_config" not in payload
    assert "thinking" not in payload
    assert chat.output_config is None


@pytest.mark.parametrize("name", ["gpt-5.1", "gpt-4o"])
def test_openai_without_effort_unchanged(name):
    # 비교 기준은 변경 전 팩토리와 같은 인자로 직접 만든 ChatOpenAI.
    # gpt-5.1 은 langchain 이 temperature 를 빼므로 None 이 '변경 전과 같음'이다.
    from langchain_openai import ChatOpenAI

    chat = _create("openai", name)
    baseline = ChatOpenAI(model=name, api_key="o", temperature=0.3, stream_usage=True)
    assert chat.reasoning_effort is None
    assert chat.temperature == baseline.temperature


def test_ollama_ignores_effort():
    chat = _create("ollama", "qwen3:8b", effort="low")
    assert "reasoning" not in chat.model_dump(exclude_none=True)


# ── T4: Claude 는 output_config.effort, thinking 은 건드리지 않음 ──────────


@pytest.mark.parametrize("name", ["claude-sonnet-5-5", "claude-sonnet-4-6"])
def test_anthropic_effort_in_output_config(name):
    chat = _create("anthropic", name, effort="low")
    payload = chat._get_request_payload("hi")
    assert payload["output_config"] == {"effort": "low"}
    assert "thinking" not in payload
    assert chat.reasoning_effort is None


# ── T5: 구조화 출력의 format 과 함께 실린다 ──────────────────────────────


def test_anthropic_effort_merges_with_structured_format():
    chat = _create("anthropic", "claude-sonnet-5-5", effort="medium")
    fmt = {"type": "json_schema", "schema": {"type": "object"}}
    payload = chat._get_request_payload("hi", output_config={"format": fmt})
    assert payload["output_config"] == {"effort": "medium", "format": fmt}


# ── T6: OpenAI 는 reasoning_effort, none 이 아니면 temperature 미전달 ─────


def test_openai_effort_sent_and_temperature_dropped():
    chat = _create("openai", "gpt-5.1", effort="low")
    assert chat.reasoning_effort == "low"
    assert chat.temperature is None


def test_openai_effort_none_keeps_temperature():
    chat = _create("openai", "gpt-5.1", effort="none")
    assert chat.reasoning_effort == "none"
    assert chat.temperature == 0.3


# ── T7: 모델이 받지 않는 값은 보내지 않는다(이중 방어) ────────────────────


@pytest.mark.parametrize("provider,name,effort", [
    ("anthropic", "claude-sonnet-4-6", "xhigh"),
    ("anthropic", "claude-haiku-4-5", "low"),
    ("openai", "gpt-4o", "low"),
    ("openai", "gpt-5.1", "minimal"),
])
def test_unsupported_effort_not_sent(provider, name, effort):
    chat = _create(provider, name, effort=effort)
    if provider == "anthropic":
        assert "output_config" not in chat._get_request_payload("hi")
    else:
        assert chat.reasoning_effort is None


def test_self_host_openai_not_sent():
    chat = _create("openai", "gpt-5.1", effort="low", base_url="http://x/v1")
    assert chat.reasoning_effort is None
