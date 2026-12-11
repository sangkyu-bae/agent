"""역할 계획기 — 기존 에이전트가 맡은 일(covered).

Plan Ref: wizard-existing-subagent-recommend FR-07.
"""

from src.domain.agent_create_pipeline.roles import RoleSplitMode
from src.infrastructure.agent_create_pipeline.role_planner import (
    ROLE_PLANNER_SYSTEM_PROMPT,
    NullRolePlanner,
)

from tests.infrastructure.agent_create_pipeline.test_role_planner import (
    CANDIDATES,
    FakeLLM,
    _planner,
)


async def _plan(llm, covered=()):
    return await _planner(llm).plan(
        user_request="여신규정 확인하고 공시·시세 담당으로 나눠줘",
        mode=RoleSplitMode.EXPLICIT,
        candidates=CANDIDATES,
        request_id="r",
        covered=covered,
    )


async def test_covered_block_in_user_prompt() -> None:
    llm = FakeLLM('{"roles": []}')
    await _plan(llm, covered=(("여신규정 담당", "규정 조항 확인"),))
    user_msg = llm.messages[-1][1]
    assert "[이미 맡은 기존 에이전트]" in user_msg
    assert "- 여신규정 담당: 규정 조항 확인" in user_msg


async def test_no_covered_keeps_prompt() -> None:
    llm = FakeLLM('{"roles": []}')
    await _plan(llm)
    assert "[이미 맡은 기존 에이전트]" not in llm.messages[-1][1]


def test_system_prompt_mentions_covered_rule() -> None:
    assert "이미 맡은 기존 에이전트" in ROLE_PLANNER_SYSTEM_PROMPT


async def test_null_planner_accepts_covered() -> None:
    result = await NullRolePlanner().plan(
        user_request="x", mode=RoleSplitMode.EXPLICIT, candidates=CANDIDATES,
        request_id="r", covered=(("a", "b"),),
    )
    assert result.degraded
