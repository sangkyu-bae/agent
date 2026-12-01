"""직답 실행 단위 근거 판정 on/off·결과 기록 (direct-answer-grounding-policy T3~T9).

Design Ref: §2.2 — 판정 결과는 GroundingOutcome 으로 돌려주고 step 요약 앞줄에 남긴다.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.direct_answer_node import create_direct_answer_node
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.application.hallucination.grounded_generation import GroundedResult
from src.domain.agent_builder.schemas import WorkerDefinition, WorkflowDefinition
from src.domain.hallucination.grounding import GroundingVerdict, UnsupportedClaim
from src.domain.hallucination.grounding_outcome import GroundingOutcome
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm_model.entity import LlmModel

ANSWER = "## 재무\n매출 300조 원이다. 요지: 흑자"
STRIPPED = "## 재무\n요지: 흑자"


def _llm(text: str = ANSWER) -> MagicMock:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=AIMessage(content=text))
    return llm


class FakeGrounded:
    def __init__(self, *, active=True, result=None):
        self.active = active
        self.corpus_max_chars = 24000
        self.result = result
        self.calls: list[dict] = []

    async def run(self, *, generate, **kw):
        self.calls.append(kw)
        text = await generate("")
        return self.result or GroundedResult(text, 1, False, True, GroundingVerdict(()))


def _compiler(grounded=None, llm=None) -> WorkflowCompiler:
    factory = MagicMock(spec=LLMFactoryInterface)
    factory.create.return_value = llm or _llm()
    return WorkflowCompiler(
        tool_factory=MagicMock(), llm_factory=factory, logger=MagicMock(),
        grounded_generator=grounded,
    )


MSGS = [{"role": "system", "content": "지침"}, {"role": "user", "content": "q"}]


@pytest.mark.asyncio
async def test_grounding_off_skips_judge():
    """T3: grounding=False → 판정 호출 0, reason=off."""
    grounded = FakeGrounded()
    response, outcome = await _compiler(grounded)._generate_direct_answer(
        _llm(), MSGS, "근거", "q", "rid", grounding=False,
    )
    assert response.content == ANSWER
    assert grounded.calls == []
    assert outcome == GroundingOutcome.skipped("off")


@pytest.mark.asyncio
async def test_inactive_grounded_is_disabled():
    """T4: 앱 설정 off·판정기 없음 → reason=disabled."""
    for grounded in (None, FakeGrounded(active=False)):
        _, outcome = await _compiler(grounded)._generate_direct_answer(
            _llm(), MSGS, "근거", "q", "rid", grounding=True,
        )
        assert outcome == GroundingOutcome.skipped("disabled")


@pytest.mark.asyncio
async def test_empty_sources_is_no_sources():
    """T5: 근거가 비면 판정하지 않는다."""
    grounded = FakeGrounded()
    _, outcome = await _compiler(grounded)._generate_direct_answer(
        _llm(), MSGS, "", "q", "rid", grounding=True,
    )
    assert grounded.calls == []
    assert outcome == GroundingOutcome.skipped("no_sources")


@pytest.mark.asyncio
async def test_judged_and_stripped_counts_and_single_judge():
    """T6: 지적 1·문장 제거 → high=1 stripped=1, 재작성 없음(max_retries=0)."""
    claim = UnsupportedClaim(
        span="매출 300조 원이다.", reason="근거 없음", severity="high"
    )
    grounded = FakeGrounded(result=GroundedResult(
        STRIPPED, 1, True, True, GroundingVerdict((claim,)),
    ))
    response, outcome = await _compiler(grounded)._generate_direct_answer(
        _llm(), MSGS, "근거", "q", "rid", grounding=True,
    )
    assert response.content == STRIPPED
    assert outcome == GroundingOutcome(judged=True, high=1, stripped=1)
    assert grounded.calls[0]["max_retries"] == 0


@pytest.mark.asyncio
async def test_high_without_strip_counts_zero_stripped():
    """펜스 안 지적처럼 문장을 지우지 못했으면 stripped=0."""
    claim = UnsupportedClaim(span="x", reason="r", severity="high")
    grounded = FakeGrounded(result=GroundedResult(
        ANSWER, 1, False, True, GroundingVerdict((claim,)),
    ))
    _, outcome = await _compiler(grounded)._generate_direct_answer(
        _llm(), MSGS, "근거", "q", "rid", grounding=True,
    )
    assert outcome == GroundingOutcome(judged=True, high=1, stripped=0)


@pytest.mark.asyncio
async def test_judge_failure_is_judge_failed():
    """T7: 판정기 실패(fail-open) → judged False → reason=judge_failed."""
    grounded = FakeGrounded(result=GroundedResult(ANSWER, 1, False, False))
    _, outcome = await _compiler(grounded)._generate_direct_answer(
        _llm(), MSGS, "근거", "q", "rid", grounding=True,
    )
    assert outcome == GroundingOutcome.skipped("judge_failed")


@pytest.mark.asyncio
async def test_node_puts_grounding_line_first_in_step_summary():
    """T8: step 요약 앞줄 = 판정 결과 (1024자 절단에도 남는다)."""
    outcome = GroundingOutcome(judged=True, high=2, stripped=1)
    generate = AsyncMock(return_value=(AIMessage(content="가" * 3000), outcome))
    node = create_direct_answer_node(
        llm=MagicMock(), system_prompt="지침", generate_answer=generate,
        logger=MagicMock(),
    )
    out = await node({"messages": [HumanMessage(content="q")], "token_usage": 0})
    summary = out["_step_output_summary"]
    assert summary.startswith("grounding=judged high=2 stripped=1")
    assert len(summary) <= 1024


def _model() -> LlmModel:
    now = datetime.now(UTC)
    return LlmModel(
        id="m", provider="openai", model_name="gpt-4o-mini", display_name="m",
        description=None, api_key_env="OPENAI_API_KEY", max_tokens=1000,
        is_active=True, is_default=True, created_at=now, updated_at=now,
    )


@pytest.mark.asyncio
async def test_compile_direct_with_grounding_off_never_judges():
    """T9: compile(direct_answer_grounding=False) 그래프는 판정을 부르지 않는다."""
    grounded = FakeGrounded()
    compiler = _compiler(grounded)
    wf = WorkflowDefinition(
        supervisor_prompt="지침",
        workers=[
            WorkerDefinition(tool_id="tavily_search", worker_id="web", description="웹")
        ],
        flow_hint="",
    )
    with patch("src.application.agent_builder.workflow_compiler.create_agent",
               return_value=MagicMock()):
        graph = await compiler.compile(
            wf, _model(), "rid", direct_answer=True, direct_answer_grounding=False,
        )
    out = await graph.ainvoke({
        "messages": [{"role": "user", "content": "q\n\n[참고 자료]\n근거"}],
        "token_usage": 0,
    })
    assert grounded.calls == []
    assert out["messages"][-1].content == ANSWER



@pytest.mark.asyncio
async def test_whitespace_sources_is_no_sources():
    """Analysis G2: 공백뿐인 근거도 no_sources — 판정기의 strip 판정과 맞춘다."""
    grounded = FakeGrounded()
    _, outcome = await _compiler(grounded)._generate_direct_answer(
        _llm(), MSGS, "  \n ", "q", "rid", grounding=True,
    )
    assert grounded.calls == []
    assert outcome == GroundingOutcome.skipped("no_sources")
