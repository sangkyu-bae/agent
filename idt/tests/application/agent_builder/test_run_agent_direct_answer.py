"""RunAgentUseCase → compile 직답 플래그 전달 (reference-direct-answer T13).

Design Ref: §4.2 — True 면 direct_answer=True, False 면 인자를 넘기지 않는다
(기존 compile 호출 형태 보존 — pii_scope·supplemental_grant 선례).
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from src.application.agent_builder.run_agent_use_case import RunAgentUseCase
from src.application.agent_builder.schemas import RunAgentRequest
from src.domain.llm_model.entity import LlmModel


def _llm_model() -> LlmModel:
    now = datetime.now(UTC)
    return LlmModel(
        id="model-1", provider="openai", model_name="gpt-4o-mini",
        display_name="m", description=None, api_key_env="OPENAI_API_KEY",
        max_tokens=128000, is_active=True, is_default=True,
        created_at=now, updated_at=now,
    )


def _bare_run_uc() -> RunAgentUseCase:
    uc = RunAgentUseCase.__new__(RunAgentUseCase)
    uc._tool_access_resolver = None
    uc._logger = MagicMock()
    uc._tracker = None
    uc._agent_skill_repo = None
    uc._memory_assembler = None
    uc._compiler = MagicMock()
    uc._compiler.compile = AsyncMock(return_value=MagicMock())
    uc._llm_model_repository = MagicMock()
    uc._llm_model_repository.find_by_id = AsyncMock(return_value=_llm_model())
    uc._build_messages = AsyncMock(return_value=[{"role": "user", "content": "q"}])
    uc._build_graph_config = MagicMock(return_value={})
    return uc


def _agent() -> MagicMock:
    agent = MagicMock(id="ag1", max_iterations=25, token_limit=40000,
                      include_user_context=True, llm_model_id="model-1",
                      temperature=0.0)
    agent.to_workflow_definition.return_value = MagicMock(workers=[])
    return agent


async def _compile_kwargs(request: RunAgentRequest) -> dict:
    uc = _bare_run_uc()
    with patch(
        "src.application.agent_builder.run_agent_use_case.build_initial_state",
        return_value={},
    ):
        await uc._prepare_graph(
            agent=_agent(), request=request, session_id="s", callback=None,
            run_id=None, request_id="req-1", auth_ctx=None,
        )
    return uc._compiler.compile.call_args.kwargs


@pytest.mark.asyncio
async def test_direct_answer_true_is_passed_to_compile():
    request = RunAgentRequest(
        query="q", user_id="7", reference_context="자료", direct_answer=True
    )
    assert (await _compile_kwargs(request))["direct_answer"] is True


@pytest.mark.asyncio
async def test_default_does_not_pass_the_argument():
    request = RunAgentRequest(query="q", user_id="7")
    assert request.direct_answer is False
    assert "direct_answer" not in await _compile_kwargs(request)


@pytest.mark.asyncio
async def test_grounding_off_is_passed_only_when_false():
    """direct-answer-grounding-policy T10: 판정을 끈 직답만 인자를 넘긴다."""
    off = RunAgentRequest(
        query="q", user_id="7", reference_context="자료",
        direct_answer=True, direct_answer_grounding=False,
    )
    assert (await _compile_kwargs(off))["direct_answer_grounding"] is False
    on = RunAgentRequest(
        query="q", user_id="7", reference_context="자료", direct_answer=True,
    )
    assert on.direct_answer_grounding is True
    assert "direct_answer_grounding" not in await _compile_kwargs(on)


@pytest.mark.asyncio
async def test_grounding_off_without_direct_answer_is_not_passed():
    """Analysis G1: 직답이 아니면 판정 옵션을 넘기지 않는다(Design §4.2)."""
    request = RunAgentRequest(query="q", user_id="7", direct_answer_grounding=False)
    assert "direct_answer_grounding" not in await _compile_kwargs(request)
