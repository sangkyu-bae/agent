"""컴파일러·승인 재개의 추론 강도 전달.

Design Ref: agent-reasoning-effort §2.2, §8.2 T10.
- compile(reasoning_effort=x) → 최상위 LLM 생성에 전달. None 이면 호출 형태 무변경.
- 서브 에이전트는 자기 저장값을 자기 모델 기준으로 다시 판정한다(부모 값 미전파).
- 승인 재개는 저장값을 실행 모델 기준으로 판정한다.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.application.agent_builder.run_agent_use_case import RunAgentUseCase
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.domain.agent_builder.schemas import SupervisorConfig, WorkerDefinition
from src.domain.llm_model.entity import LlmModel
from tests.application.agent_builder.test_agent_iteration_limit import _make_agent
from tests.application.agent_builder.test_workflow_compiler import (
    _make_compiler,
    _make_workflow,
)


def _model(model_id: str, name: str, provider: str = "anthropic") -> LlmModel:
    now = datetime.now(timezone.utc)
    return LlmModel(
        id=model_id, provider=provider, model_name=name, display_name=name,
        description=None, api_key_env="K", max_tokens=None, is_active=True,
        is_default=False, created_at=now, updated_at=now,
    )


@pytest.mark.asyncio
async def test_compile_passes_effort_to_factory():
    compiler, _ = _make_compiler()
    llm_model = _model("m", "claude-sonnet-5-5")
    with patch("src.application.agent_builder.workflow_compiler.create_agent",
               return_value=MagicMock()):
        await compiler.compile(
            _make_workflow(), llm_model, "req-1", temperature=0.5,
            reasoning_effort="low",
        )
    compiler._llm_factory.create.assert_called_once_with(
        llm_model, 0.5, reasoning_effort="low",
    )


@pytest.mark.asyncio
async def test_compile_without_effort_keeps_call_shape():
    compiler, _ = _make_compiler()
    llm_model = _model("m", "claude-sonnet-5-5")
    with patch("src.application.agent_builder.workflow_compiler.create_agent",
               return_value=MagicMock()):
        await compiler.compile(_make_workflow(), llm_model, "req-1", temperature=0.5)
    compiler._llm_factory.create.assert_called_once_with(llm_model, 0.5)


async def _compile_sub(sub_agent, sub_model, parent_model):
    compiler = WorkflowCompiler(
        tool_factory=MagicMock(), llm_factory=MagicMock(), logger=MagicMock(),
    )
    compiler._agent_repository = MagicMock()
    compiler._agent_repository.find_by_id = AsyncMock(return_value=sub_agent)
    compiler._llm_model_repository = MagicMock()
    compiler._llm_model_repository.find_by_id = AsyncMock(return_value=sub_model)
    compiler.compile = AsyncMock(return_value=MagicMock())
    compiler._wrap_sub_agent = MagicMock(return_value=lambda s: s)
    worker_def = WorkerDefinition(
        tool_id="sub_agent", worker_id="sub_w", description="d",
        sort_order=0, worker_type="sub_agent", ref_agent_id=sub_agent.id,
    )
    await compiler._compile_sub_agent(
        worker_def, parent_model, "req-1", 0.7, SupervisorConfig(),
        1, set(), tracker=None, callback=None, run_id=None,
        auth_ctx=None, include_user_context=True, subject_user_id=None,
        tool_access=None, excluded_sink=None,
    )
    return compiler.compile.call_args.kwargs


@pytest.mark.asyncio
async def test_sub_agent_uses_own_stored_effort():
    sub_agent = _make_agent()
    sub_agent.llm_model_id = "sub-model"
    sub_agent.reasoning_effort = "high"
    kwargs = await _compile_sub(
        sub_agent, _model("sub-model", "claude-sonnet-4-6"),
        _model("parent", "claude-opus-5-5"),
    )
    assert kwargs["reasoning_effort"] == "high"


@pytest.mark.asyncio
async def test_sub_agent_effort_invalid_for_its_model_dropped():
    sub_agent = _make_agent()
    sub_agent.llm_model_id = "sub-model"
    sub_agent.reasoning_effort = "low"
    kwargs = await _compile_sub(
        sub_agent, _model("sub-model", "gpt-4o", provider="openai"),
        _model("parent", "claude-opus-5-5"),
    )
    assert kwargs["reasoning_effort"] is None


@pytest.mark.asyncio
async def test_sub_agent_without_effort_gets_none():
    sub_agent = _make_agent()
    sub_agent.llm_model_id = "sub-model"
    kwargs = await _compile_sub(
        sub_agent, _model("sub-model", "claude-sonnet-5-5"),
        _model("parent", "claude-opus-5-5"),
    )
    assert kwargs["reasoning_effort"] is None


def _resume_use_case(model: LlmModel) -> RunAgentUseCase:
    uc = RunAgentUseCase.__new__(RunAgentUseCase)
    uc._tool_access_resolver = None
    uc._logger = MagicMock()
    uc._tracker = None
    uc._agent_skill_repo = None
    uc._memory_assembler = None
    uc._pii_masker = None
    uc._compiler = MagicMock()
    uc._compiler.compile = AsyncMock(return_value=MagicMock(
        ainvoke=AsyncMock(return_value={"messages": []})
    ))
    uc._llm_model_repository = MagicMock()
    uc._llm_model_repository.find_by_id = AsyncMock(return_value=model)
    uc._parse_result = MagicMock(return_value=("답", None))
    return uc


@pytest.mark.asyncio
async def test_resume_uses_stored_effort():
    uc = _resume_use_case(_model("m", "claude-sonnet-5-5"))
    agent = _make_agent()
    agent.reasoning_effort = "medium"
    await uc._resume_graph({}, agent, "req-1", subject_user_id="u")
    assert uc._compiler.compile.call_args.kwargs["reasoning_effort"] == "medium"


@pytest.mark.asyncio
async def test_resume_drops_effort_invalid_for_model():
    uc = _resume_use_case(_model("m", "gpt-4o", provider="openai"))
    agent = _make_agent()
    agent.reasoning_effort = "medium"
    await uc._resume_graph({}, agent, "req-1", subject_user_id="u")
    assert uc._compiler.compile.call_args.kwargs["reasoning_effort"] is None
