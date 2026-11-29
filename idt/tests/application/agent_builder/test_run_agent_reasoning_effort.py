"""실행 경로의 추론 강도 해석·전달·기록.

Design Ref: agent-reasoning-effort §2.2 (해석 순서), §8.2 T8·T9·T13·T14.
- 최종값은 관측 기록 전에 한 번 정해 compile 과 ai_run 에 같은 값을 넘긴다.
- effort 가 관여하지 않으면(덮어쓰기·저장값 모두 없음) 모델 추가 조회도 없다.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from src.application.agent_builder.schemas import (
    RunAgentHttpRequest,
    RunAgentRequest,
)
from src.domain.llm_model.entity import LlmModel
from tests.application.agent_builder.test_run_agent_model_override import (
    AGENT_MODEL_ID,
    _compile_kwargs,
    _make_use_case,
)


def _claude(model_id: str, name: str = "claude-sonnet-4-6") -> LlmModel:
    now = datetime.now(timezone.utc)
    return LlmModel(
        id=model_id, provider="anthropic", model_name=name, display_name=name,
        description=None, api_key_env="ANTHROPIC_API_KEY", max_tokens=None,
        is_active=True, is_default=False, created_at=now, updated_at=now,
    )


def _use_claude(mocks, name: str = "claude-sonnet-4-6") -> None:
    mocks["llm_model_repo"].find_by_id = AsyncMock(
        side_effect=lambda model_id, request_id: _claude(model_id, name)
    )


async def _run(use_case, agent, **request_kw):
    await use_case.execute(
        agent.id, RunAgentRequest(query="q", user_id="u", **request_kw), "req-1",
    )


# ── 기존 경로 무변경 ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_no_effort_passes_none_and_loads_model_once():
    use_case, agent, mocks = _make_use_case()
    await _run(use_case, agent)
    assert _compile_kwargs(mocks)["reasoning_effort"] is None
    assert mocks["tracker"].start_run.await_args.kwargs["reasoning_effort"] is None
    mocks["llm_model_repo"].find_by_id.assert_awaited_once_with(AGENT_MODEL_ID, "req-1")


# ── T8·T9: 해석과 단일 지점 전달 ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_stored_effort_used_and_recorded():
    use_case, agent, mocks = _make_use_case()
    _use_claude(mocks)
    agent.reasoning_effort = "medium"
    await _run(use_case, agent)
    assert _compile_kwargs(mocks)["reasoning_effort"] == "medium"
    assert mocks["tracker"].start_run.await_args.kwargs["reasoning_effort"] == "medium"


@pytest.mark.asyncio
async def test_override_wins_over_stored():
    use_case, agent, mocks = _make_use_case()
    _use_claude(mocks)
    agent.reasoning_effort = "medium"
    await _run(use_case, agent, reasoning_effort_override="low")
    assert _compile_kwargs(mocks)["reasoning_effort"] == "low"
    assert mocks["tracker"].start_run.await_args.kwargs["reasoning_effort"] == "low"
    assert agent.reasoning_effort == "medium"  # 요청 범위 — 정의는 그대로


@pytest.mark.asyncio
async def test_unsupported_override_falls_back_to_stored_with_warning():
    use_case, agent, mocks = _make_use_case()
    _use_claude(mocks, "claude-sonnet-4-6")  # xhigh 없음
    agent.reasoning_effort = "medium"
    await _run(use_case, agent, reasoning_effort_override="xhigh")
    assert _compile_kwargs(mocks)["reasoning_effort"] == "medium"
    warnings = [c.args[0] for c in use_case._logger.warning.call_args_list]
    assert "reasoning effort override ignored" in warnings


@pytest.mark.asyncio
async def test_stored_effort_invalid_for_model_dropped_with_warning():
    use_case, agent, mocks = _make_use_case()  # 기본 픽스처 모델은 미지원 openai
    agent.reasoning_effort = "low"
    await _run(use_case, agent)
    assert _compile_kwargs(mocks)["reasoning_effort"] is None
    warnings = [c.args[0] for c in use_case._logger.warning.call_args_list]
    assert "stored reasoning effort ignored" in warnings


@pytest.mark.asyncio
async def test_effort_judged_against_overridden_model():
    """모델 덮어쓰기(스윕)와 함께 오면 실행 모델 기준으로 판정한다."""
    use_case, agent, mocks = _make_use_case()
    mocks["llm_model_repo"].find_by_id = AsyncMock(
        side_effect=lambda model_id, request_id: (
            _claude(model_id, "claude-sonnet-5-5") if model_id == "m-new"
            else _claude(model_id, "claude-sonnet-4-6")
        )
    )
    await _run(
        use_case, agent, llm_model_id_override="m-new",
        reasoning_effort_override="xhigh",
    )
    assert _compile_kwargs(mocks)["reasoning_effort"] == "xhigh"


# ── T14: 요청 스키마 노출 계약 ───────────────────────────────────────────


def test_request_default_is_none():
    assert RunAgentRequest(query="q", user_id="u").reasoning_effort_override is None


def test_request_rejects_unknown_value():
    with pytest.raises(ValueError):
        RunAgentRequest(query="q", user_id="u", reasoning_effort_override="turbo")


def test_http_body_exposes_override_but_still_hides_reference_context():
    schema = RunAgentHttpRequest.model_json_schema()
    assert "reasoning_effort_override" in schema["properties"]
    assert "reference_context" not in schema["properties"]
    body = RunAgentHttpRequest.model_validate(
        {"query": "q", "user_id": "u", "reasoning_effort_override": "low",
         "reference_context": "주입"}
    )
    assert body.reasoning_effort_override == "low"
    assert body.reference_context is None
