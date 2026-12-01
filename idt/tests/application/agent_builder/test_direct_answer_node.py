"""direct_answer 노드 단위 테스트 (reference-direct-answer T5~T8).

Design Ref: reference-direct-answer §2.2 — 참고 자료를 다 받은 내부 호출은
supervisor 없이 에이전트 지침으로 바로 답을 쓰고, 참고 자료를 근거로 판정한다.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.direct_answer_node import (
    build_direct_sources,
    create_direct_answer_node,
    direct_question,
)
from src.application.agent_builder.reference_context import REFERENCE_HEADER
from src.domain.agent_run.value_objects import RunPurpose

PROMPT = "너는 국내 상장 종목 분석 리포트의 '재무' 섹션 담당이다."
QUERY = "삼성전자(005930) — '재무'을(를) 작성하라."
REFERENCE = "[근거 dart_financials]\n매출액 300조 원"


def _user_message() -> HumanMessage:
    return HumanMessage(content=f"{QUERY}\n\n{REFERENCE_HEADER}\n{REFERENCE}")


def _make_node(generate: AsyncMock, *, corpus_max_chars: int | None = None):
    return create_direct_answer_node(
        llm=MagicMock(),
        system_prompt=PROMPT,
        generate_answer=generate,
        logger=MagicMock(),
        corpus_max_chars=corpus_max_chars,
    )


def _generate(answer: str = "## 재무\n요지: 흑자") -> AsyncMock:
    # direct-answer-grounding-policy: 생성 함수는 (답, 판정 결과)를 돌려준다
    from src.domain.hallucination.grounding_outcome import GroundingOutcome

    return AsyncMock(
        return_value=(AIMessage(content=answer), GroundingOutcome.skipped("off"))
    )


class TestDirectAnswerPrompt:
    @pytest.mark.asyncio
    async def test_system_is_agent_prompt_without_fallback_blocks(self):
        """T5: system = 에이전트 지침. 범용 종합 지시·결과 없음 폴백 블록이 없다."""
        generate = _generate()
        await _make_node(generate)({"messages": [_user_message()], "token_usage": 0})

        llm_messages = generate.call_args.args[1]
        assert llm_messages[0] == {"role": "system", "content": PROMPT}
        assert "(수집된 결과 없음)" not in llm_messages[0]["content"]
        assert "종합하여" not in llm_messages[0]["content"]
        assert REFERENCE in llm_messages[-1].content

    @pytest.mark.asyncio
    async def test_sources_start_with_reference_and_include_prompt(self):
        """T6: 근거는 참고 자료가 앞, 지침이 뒤 — 판정 상한에서 근거가 남는다."""
        generate = _generate()
        await _make_node(generate)({"messages": [_user_message()], "token_usage": 0})

        sources = generate.call_args.args[2]
        assert sources.index(REFERENCE) < sources.index(PROMPT)
        question = generate.call_args.args[3]
        assert question == QUERY
        assert REFERENCE not in question


class TestDirectAnswerResult:
    @pytest.mark.asyncio
    async def test_returns_single_message_and_marks_last_worker(self):
        """T7: 반환 — 답 1건, last_worker_id='direct_answer', 토큰 추정 누적."""
        generate = _generate("가" * 400)
        out = await _make_node(generate)(
            {"messages": [_user_message()], "token_usage": 10}
        )
        assert len(out["messages"]) == 1
        assert out["messages"][0].content == "가" * 400
        assert out["last_worker_id"] == "direct_answer"
        assert out["token_usage"] == 110

    @pytest.mark.asyncio
    async def test_sets_final_answer_purpose(self):
        """T8: ai_llm_call.purpose 를 supervisor 가 아닌 final_answer 로 기록한다."""
        ctx = MagicMock()
        with patch(
            "src.application.agent_builder.supervisor_nodes.get_current_run_context",
            return_value=ctx,
        ):
            await _make_node(_generate())(
                {"messages": [_user_message()], "token_usage": 0}
            )
        ctx.callback.set_purpose.assert_called_with(RunPurpose.FINAL_ANSWER)


class TestHelpers:
    def test_question_without_reference_is_whole_message(self):
        assert direct_question([HumanMessage(content="그냥 질문")]) == "그냥 질문"

    def test_sources_without_reference_still_include_prompt(self):
        sources = build_direct_sources(PROMPT, [HumanMessage(content="그냥 질문")])
        assert "그냥 질문" in sources and PROMPT in sources

    @pytest.mark.asyncio
    async def test_logs_when_sources_exceed_corpus_limit(self):
        logger = MagicMock()
        node = create_direct_answer_node(
            llm=MagicMock(), system_prompt=PROMPT, generate_answer=_generate(),
            logger=logger, corpus_max_chars=10,
        )
        await node({"messages": [_user_message()], "token_usage": 0})
        events = [c.args[0] for c in logger.info.call_args_list]
        assert "direct_answer grounding corpus truncated" in events

    @pytest.mark.asyncio
    async def test_warns_when_no_reference_context(self):
        logger = MagicMock()
        node = create_direct_answer_node(
            llm=MagicMock(), system_prompt=PROMPT, generate_answer=_generate(),
            logger=logger,
        )
        await node({"messages": [HumanMessage(content="질문")], "token_usage": 0})
        logger.warning.assert_called_once()
