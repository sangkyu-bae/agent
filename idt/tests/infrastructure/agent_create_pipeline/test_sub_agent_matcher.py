"""기존 에이전트 매처 LLM 어댑터.

Design Ref: wizard-existing-subagent-recommend §4.2, §10.4.
"""

import json

from src.domain.agent_create_pipeline.sub_agent_match import (
    SubAgentCandidateRef,
    SubAgentMatchPolicy,
    SubAgentPick,
)
from src.infrastructure.agent_create_pipeline.sub_agent_matcher import (
    SUB_AGENT_MATCHER_SYSTEM_PROMPT,
    LLMSubAgentMatcher,
    NullSubAgentMatcher,
    build_user_prompt,
)
from src.infrastructure.config.agent_create_pipeline_config import (
    AgentPipelineConfig,
)

from tests.application.agent_create_pipeline.test_use_case import FakeLogger
from tests.infrastructure.agent_create_pipeline.test_role_planner import (
    FakeFactory,
    FakeLLM,
    _model,
)

CANDIDATES = (
    SubAgentCandidateRef(
        "id-1", "여신규정 담당", "여신 내규 조항을 찾아 답한다", "owned"
    ),
    SubAgentCandidateRef("id-2", "주가 분석", "종목 시세를 분석한다", "public"),
)


def _matcher(llm, timeout=5.0):
    return LLMSubAgentMatcher(
        llm_factory=FakeFactory(llm), llm_model=_model(),
        logger=FakeLogger(), timeout_sec=timeout,
    )


async def _match(matcher, candidates=CANDIDATES):
    return await matcher.match(
        user_request="여신규정을 확인해서 심사 의견서를 쓰는 에이전트",
        candidates=candidates, request_id="r",
    )


async def test_parses_matches() -> None:
    raw = {"matches": [{"id": "a1", "task": "규정 조항 확인"}]}
    llm = FakeLLM(json.dumps(raw, ensure_ascii=False))
    result = await _match(_matcher(llm))
    assert not result.degraded
    assert result.picks == (SubAgentPick("a1", "규정 조항 확인"),)


async def test_prompt_shows_numbered_name_and_description_only() -> None:
    llm = FakeLLM('{"matches": []}')
    await _match(_matcher(llm))
    user_msg = llm.messages[-1][1]
    assert "[a1] 여신규정 담당 — 여신 내규 조항을 찾아 답한다" in user_msg
    assert "[a2] 주가 분석" in user_msg
    assert "id-1" not in user_msg  # 실제 id 는 LLM 에 보이지 않는다
    assert "심사 의견서" in user_msg


async def test_description_preview_clamped() -> None:
    long = SubAgentCandidateRef("x", "긴 설명", "가" * 500, "owned")
    text = build_user_prompt("요청", SubAgentMatchPolicy.alias_book([long]))
    assert "가" * SubAgentMatchPolicy.DESCRIPTION_PREVIEW in text
    assert "가" * (SubAgentMatchPolicy.DESCRIPTION_PREVIEW + 1) not in text


async def test_empty_matches_is_not_degraded() -> None:
    result = await _match(_matcher(FakeLLM('{"matches": []}')))
    assert not result.degraded and result.picks == ()


async def test_no_candidates_skips_llm() -> None:
    llm = FakeLLM('{"matches": []}')
    result = await _match(_matcher(llm), candidates=())
    assert result.picks == () and not result.degraded
    assert llm.messages is None


async def test_fenced_json_and_bad_items_skipped() -> None:
    raw = {"matches": [{"id": "a2", "task": "시세"}, {"id": 3}, "x", {"task": "t"}]}
    fenced = "```json\n" + json.dumps(raw, ensure_ascii=False) + "\n```"
    result = await _match(_matcher(FakeLLM(fenced)))
    assert result.picks == (SubAgentPick("a2", "시세"),)


async def test_invalid_json_degrades() -> None:
    result = await _match(_matcher(FakeLLM("없음")))
    assert result.degraded and result.picks == ()


async def test_wrong_shape_degrades() -> None:
    result = await _match(_matcher(FakeLLM('{"matches": "a1"}')))
    assert result.degraded


async def test_llm_error_degrades() -> None:
    result = await _match(_matcher(FakeLLM(error=RuntimeError("boom"))))
    assert result.degraded and "실패" in result.reason


async def test_timeout_degrades() -> None:
    llm = FakeLLM('{"matches": []}', delay=0.2)
    result = await _match(_matcher(llm, timeout=0.01))
    assert result.degraded and "시간" in result.reason


async def test_null_matcher_degrades() -> None:
    result = await NullSubAgentMatcher().match(
        user_request="x", candidates=CANDIDATES, request_id="r"
    )
    assert result.degraded and result.picks == ()


def test_system_prompt_contract() -> None:
    """출력 키는 출력 예시에, 판단 근거·빈 목록 규칙은 문장으로.

    llm-id-selection-contract — 받을 키는 시스템 프롬프트 출력 예시에 둔다.
    """
    p = SUB_AGENT_MATCHER_SYSTEM_PROMPT
    assert '{"matches": [{"id": "a1", "task": "' in p
    assert '{"matches": []}' in p
    assert "이름·설명만" in p
    assert "빈 목록" in p
    assert "번호를 새로 만들지 않는다" in p


def test_timeout_config_default() -> None:
    assert AgentPipelineConfig().AGENT_PIPELINE_SUBAGENT_MATCHER_TIMEOUT_SEC == 20.0
