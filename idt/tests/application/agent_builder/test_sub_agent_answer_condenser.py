"""SubAgentAnswerCondenser 단위 테스트 (sub-agent-handoff-quality §3.3 D-1~D-6)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage
from src.application.agent_builder.sub_agent_answer_condenser import (
    SubAgentAnswerCondenser,
)
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG

FINANCE = "[finance]\n재무제표 " + "가" * 900 + " 당기순이익 34,451억원"
DISCLOSURE = "[disclosure]\n공시 목록 " + "나" * 900 + " 2026-11-14 분기보고서"
PARTS = [
    ("finance", FINANCE.split("\n", 1)[1]),
    ("disclosure", DISCLOSURE.split("\n", 1)[1]),
]
ANSWER = FINANCE + "\n\n" + DISCLOSURE


def _llm(content=None, side_effect=None):
    llm = MagicMock()
    llm.ainvoke = AsyncMock(
        return_value=MagicMock(content=content), side_effect=side_effect
    )
    return llm


def _condenser(llm, max_chars=500, timeout_s=5.0):
    logger = MagicMock()
    resolver = UtilityLLMResolver.fixed(llm, logger, "test")
    return SubAgentAnswerCondenser(
        resolver, logger, max_chars=max_chars, timeout_s=timeout_s
    ), logger


@pytest.mark.asyncio
async def test_d1_under_limit_returns_raw_without_llm():
    llm = _llm("unused")
    condenser, _ = _condenser(llm, max_chars=10_000)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.mode == "raw" and out.text == ANSWER
    llm.ainvoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_d2_over_limit_uses_summary_with_internal_tag():
    summary = "[finance]\n당기순이익 34,451억원\n\n[disclosure]\n2026-11-14 분기보고서"
    llm = _llm(summary)
    condenser, logger = _condenser(llm)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.mode == "summary" and out.text == summary
    config = llm.ainvoke.call_args.kwargs["config"]
    assert INTERNAL_LLM_TAG in config["tags"]
    logger.warning.assert_not_called()


@pytest.mark.asyncio
async def test_d3_invented_number_falls_back_to_cut():
    llm = _llm("[finance]\n당기순이익 3.4조원")
    condenser, logger = _condenser(llm)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.mode == "cut" and out.reason == "invented_numbers"
    assert "당기순이익 34,451억원" in out.text
    assert logger.warning.call_args.kwargs["invented_count"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("effect, reason", [
    (RuntimeError("boom"), "error"),
    (TimeoutError(), "timeout"),
])
async def test_d4_failure_falls_back_to_cut(effect, reason):
    llm = _llm(side_effect=effect)
    condenser, logger = _condenser(llm)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.mode == "cut" and out.reason == reason
    logger.warning.assert_called_once()


@pytest.mark.asyncio
async def test_d4_slow_llm_times_out():
    async def slow(*_a, **_k):
        await asyncio.sleep(1)
        return MagicMock(content="x")

    llm = MagicMock()
    llm.ainvoke = slow
    condenser, _ = _condenser(llm, timeout_s=0.01)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.reason == "timeout"


@pytest.mark.asyncio
async def test_d5_too_long_summary_falls_back_to_cut():
    llm = _llm("요약 " * 400)
    condenser, _ = _condenser(llm)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.mode == "cut" and out.reason == "summary_too_long"


@pytest.mark.asyncio
async def test_d6_cut_keeps_each_worker_head_and_tail():
    llm = _llm(side_effect=RuntimeError("boom"))
    condenser, _ = _condenser(llm, max_chars=600)
    out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert "[finance]" in out.text and "[disclosure]" in out.text
    assert "재무제표" in out.text and "당기순이익 34,451억원" in out.text
    assert "공시 목록" in out.text and "2026-11-14 분기보고서" in out.text
    assert len(out.text) <= 600


@pytest.mark.asyncio
async def test_single_part_cut_keeps_head_tail_under_worker_header():
    body = "앞" + "x" * 2000 + "뒤"
    llm = _llm(side_effect=RuntimeError("boom"))
    condenser, _ = _condenser(llm, max_chars=300)
    out = await condenser.condense(body, [("finance", body)], "sub_worker", "req")
    assert out.text.startswith("[finance]") and "앞" in out.text and "뒤" in out.text


@pytest.mark.asyncio
async def test_log_has_counts_not_body():
    llm = _llm("[finance]\n당기순이익 34,451억원")
    condenser, logger = _condenser(llm)
    await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    kwargs = logger.info.call_args.kwargs
    assert kwargs["mode"] == "summary"
    assert kwargs["original_chars"] == len(ANSWER)
    assert all("당기순이익" not in str(v) for v in kwargs.values())


def test_collect_parts_keeps_latest_per_worker():
    from src.application.agent_builder.sub_agent_result import (
        collect_sub_agent_answer,
        collect_sub_agent_parts,
    )

    messages = [
        AIMessage(content="첫 재무", name="finance"),
        AIMessage(content="공시", name="disclosure"),
        AIMessage(content="재시도 재무", name="finance"),
    ]
    assert collect_sub_agent_parts(messages) == [
        ("finance", "재시도 재무"), ("disclosure", "공시"),
    ]
    assert collect_sub_agent_answer(messages) == (
        "[finance]\n재시도 재무\n\n[disclosure]\n공시"
    )


def test_main_wires_condenser_and_reference_limit():
    """sub-agent-handoff-quality §3.1·§3.3 — main 의 WorkflowCompiler 배선 계약."""
    import ast
    from pathlib import Path

    main = Path(__file__).resolve().parents[3] / "src" / "api" / "main.py"
    tree = ast.parse(main.read_text(encoding="utf-8"))
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "WorkflowCompiler"
    ]
    assert calls
    for call in calls:
        kws = {k.arg: k.value for k in call.keywords}
        assert "sub_agent_answer_condenser" in kws
        strategy = kws["sub_agent_context_strategy"]
        assert any(k.arg == "reference_max_chars" for k in strategy.keywords)


@pytest.mark.asyncio
async def test_d7_summary_call_is_recorded_as_summarizer():
    """Act-1 G-3: 요약 호출은 ai_llm_call purpose summarizer, 끝나면 원래 purpose."""
    from unittest.mock import patch

    from src.domain.agent_run.value_objects import RunPurpose

    class Cb:
        current_purpose = RunPurpose.SUPERVISOR

        def set_purpose(self, p):
            self.current_purpose = p

    cb = Cb()
    seen = []
    summary = "[finance]\n당기순이익 34,451억원"

    async def _ainvoke(*_args, **_kwargs):
        seen.append(cb.current_purpose)
        return MagicMock(content=summary)

    llm = MagicMock()
    llm.ainvoke = _ainvoke
    condenser, _ = _condenser(llm)
    with patch(
        "src.application.agent_run.purpose_scope.get_current_run_context",
        return_value=MagicMock(callback=cb),
    ):
        out = await condenser.condense(ANSWER, PARTS, "sub_worker", "req")
    assert out.mode == "summary"
    assert seen == [RunPurpose.SUMMARIZER]
    assert cb.current_purpose is RunPurpose.SUPERVISOR


def test_d8_prompt_forbids_new_calculations():
    """Act-1 G-2: 원문에 없는 개수·합계·비율을 새로 계산하지 않게 지시한다."""
    from src.application.agent_builder.sub_agent_answer_condenser import _SYSTEM_PROMPT

    assert "새로 계산" in _SYSTEM_PROMPT
