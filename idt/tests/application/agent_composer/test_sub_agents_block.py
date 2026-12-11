"""Fix 탭 하위 에이전트 구성 전달 (sub-agent-handoff-quality Design §3.5 F-1·F-2)."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError
from src.application.agent_composer.composer import AgentComposer
from src.application.agent_composer.planner import AgentPlanner
from src.application.agent_composer.schemas import (
    ComposeCurrentConfig,
    ComposeSubAgent,
)
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.agent_composer.schemas import CandidateTool

from tests.application.agent_composer.test_agent_composer import (
    _make_output as _compose_output,
)
from tests.application.agent_composer.test_agent_planner import (
    _make_output as _plan_output,
)


def _candidates():
    return [CandidateTool(tool_id="tavily_search", name="웹 검색",
                          description="웹 검색", source="internal")]


def _llm(output):
    llm = MagicMock()
    llm.with_structured_output = MagicMock(return_value=llm)
    llm.ainvoke = AsyncMock(return_value=output)
    return llm


def _system(llm) -> str:
    return llm.ainvoke.call_args[0][0][0]["content"]


def _config(sub_agents):
    return ComposeCurrentConfig(
        name="삼성전자 보고서",
        system_prompt="기존 프롬프트",
        tool_ids=["tavily_search"],
        sub_agents=sub_agents,
    )


SUBS = [
    ComposeSubAgent(name="공시·재무 담당", description="공시와 재무 조회"),
    ComposeSubAgent(name="시세 담당", description="주가 조회"),
]


@pytest.mark.asyncio
async def test_f1_composer_lists_connected_sub_agents():
    llm = _llm(_compose_output())
    logger = MagicMock()
    composer = AgentComposer(
        llm_resolver=UtilityLLMResolver.fixed(llm, logger, "c"), logger=logger
    )
    await composer.compose(
        "간결하게", _candidates(), "r1", current_config=_config(SUBS)
    )
    system = _system(llm)
    assert "[연결된 하위 에이전트]" in system
    assert "- 공시·재무 담당: 공시와 재무 조회" in system
    assert "목록에 없는 담당" in system


@pytest.mark.asyncio
async def test_f1_composer_without_sub_agents_forbids_them():
    llm = _llm(_compose_output())
    logger = MagicMock()
    composer = AgentComposer(
        llm_resolver=UtilityLLMResolver.fixed(llm, logger, "c"), logger=logger
    )
    await composer.compose("간결하게", _candidates(), "r1", current_config=_config([]))
    system = _system(llm)
    assert "하위 에이전트가 없습니다" in system


@pytest.mark.asyncio
async def test_f1_planner_lists_connected_sub_agents():
    llm = _llm(_plan_output())
    logger = MagicMock()
    planner = AgentPlanner(
        llm_resolver=UtilityLLMResolver.fixed(llm, logger, "p"), logger=logger
    )
    await planner.plan("간결하게", _candidates(), "r1", current_config=_config(SUBS))
    system = _system(llm)
    assert "- 시세 담당: 주가 조회" in system


def test_f2_sub_agents_optional_and_bounded():
    assert ComposeCurrentConfig().sub_agents == []
    with pytest.raises(ValidationError):
        ComposeCurrentConfig(sub_agents=[{"name": "x" * 201, "description": ""}])
    with pytest.raises(ValidationError):
        ComposeCurrentConfig(
            sub_agents=[{"name": f"n{i}", "description": ""} for i in range(11)]
        )
