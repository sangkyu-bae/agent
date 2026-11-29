"""AgentDefinition.reasoning_effort 필드와 모델 지원 검증.

Design Ref: agent-reasoning-effort §3.2 (엔티티), §4.2 (검증 규칙).
"""
import uuid
from datetime import datetime, timezone

import pytest

from src.domain.agent_builder.schemas import AgentDefinition
from src.domain.llm.reasoning_effort_policy import (
    ReasoningEffortNotSupportedError,
    ensure_effort_supported,
)
from src.domain.llm_model.entity import LlmModel


def _agent(**kw) -> AgentDefinition:
    now = datetime.now(timezone.utc)
    return AgentDefinition(
        id=str(uuid.uuid4()), user_id="u", name="n", description="d",
        system_prompt="p", flow_hint="f", workers=[], llm_model_id="m",
        status="active", created_at=now, updated_at=now, **kw,
    )


def _model(provider: str, name: str) -> LlmModel:
    now = datetime.now(timezone.utc)
    return LlmModel(
        id="m", provider=provider, model_name=name, display_name=name,
        description=None, api_key_env="K", max_tokens=None, is_active=True,
        is_default=False, created_at=now, updated_at=now,
    )


def test_default_is_none():
    assert _agent().reasoning_effort is None


def test_unknown_value_rejected():
    with pytest.raises(ValueError, match="reasoning_effort"):
        _agent(reasoning_effort="turbo")


def test_apply_update_omitted_keeps_value():
    agent = _agent(reasoning_effort="low")
    agent.apply_update(system_prompt=None, name="x")
    assert agent.reasoning_effort == "low"


def test_apply_update_none_clears_value():
    agent = _agent(reasoning_effort="low")
    agent.apply_update(system_prompt=None, name=None, reasoning_effort=None)
    assert agent.reasoning_effort is None


def test_apply_update_sets_value():
    agent = _agent()
    agent.apply_update(system_prompt=None, name=None, reasoning_effort="high")
    assert agent.reasoning_effort == "high"


def test_ensure_supported_passes_for_none_and_valid():
    ensure_effort_supported(None, _model("openai", "gpt-4o"))
    ensure_effort_supported("low", _model("anthropic", "claude-sonnet-5-5"))


def test_ensure_supported_raises_with_supported_list():
    with pytest.raises(ReasoningEffortNotSupportedError) as exc:
        ensure_effort_supported("xhigh", _model("anthropic", "claude-sonnet-4-6"))
    assert exc.value.supported == ("low", "medium", "high", "max")
    assert exc.value.effort == "xhigh"
    assert isinstance(exc.value, ValueError)


def test_ensure_supported_raises_for_unsupported_model():
    with pytest.raises(ReasoningEffortNotSupportedError) as exc:
        ensure_effort_supported("low", _model("ollama", "qwen3:8b"))
    assert exc.value.supported == ()
